"""Optional model process. Run only in the user's trusted model environment.

The parent passes anonymous, centred and independently rotated surfaces in mm.
There is no path to an inventory, annotation, guide or reference pose in the
request. No Sherd Fit dependencies (or changes to the model trees) required.
"""

import json
from pathlib import Path
import random
import sys
import tempfile

import numpy as np


def rotation(matrix):
    """Nearest proper rotation. Reject reflections before correcting roundoff."""
    if (not np.isfinite(matrix).all() or np.linalg.det(matrix) <= 0
            or np.linalg.norm(matrix.T @ matrix - np.eye(3)) > .002):
        raise ValueError("model returned a non-rigid rotation")
    u, _, vt = np.linalg.svd(matrix)
    return u @ vt


def pose(r, t):
    matrix = np.eye(4)
    matrix[:3, :3] = rotation(np.asarray(r, float))
    matrix[:3, 3] = t
    return matrix


def fit_points(source, target):
    """Rigid least squares. Only the transform may cross back to the assembler."""
    x, y = source.mean(0), target.mean(0)
    u, s, vt = np.linalg.svd((target-y).T @ (source-x))
    if s[1] <= 1.e-10:
        raise ValueError("model collapsed a surface into a line or point")
    if np.linalg.det(u @ vt) < 0:
        u[:, -1] *= -1
    r = u @ vt
    return pose(r, y - r @ x)


def _seed(torch, seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def _attention(qkv, dropout_p=0., softmax_scale=None, causal=False, softcap=0.):
    """CPU reference for dense, unmasked self-attention in the release models."""
    import torch

    if dropout_p or causal or softcap:
        raise ValueError("this CPU route supports plain inference attention only")
    q, k, v = (t.transpose(1, 2).float() for t in qkv.unbind(dim=2))
    out = torch.nn.functional.scaled_dot_product_attention(q, k, v, scale=softmax_scale)
    return out.transpose(1, 2).contiguous().to(qkv.dtype)


def _variable_attention(qkv, cu_seqlens, max_seqlen, **kwargs):
    """Keep attention inside the original segments, including padded PTv3 blocks."""
    import torch

    sizes = torch.diff(cu_seqlens).tolist()
    if not sizes or min(sizes) < 0 or max(sizes) > int(max_seqlen) or sum(sizes) != len(qkv):
        raise ValueError("invalid attention segment sizes")
    # Run equally sized sequences as a batch. A single large packed score
    # matrix would allow cross-fragment leakage and waste quadratic memory.
    chunks = torch.split(qkv, sizes)
    same = {}
    for i, size in enumerate(sizes):
        if size:
            same.setdefault(size, []).append(i)
    result = list(chunks)
    for ids in same.values():
        block = _attention(torch.stack([chunks[i] for i in ids]), **kwargs)
        for i, item in zip(ids, block):
            result[i] = item
    return torch.cat(result).contiguous()


def _cpu_attention():
    # This process serves one model and exits. Rebind only the two packed
    # CUDA kernels used by its attention layers. No files in the external
    # environment are altered and GPU execution never enters this branch.
    import flash_attn

    flash_attn.flash_attn_qkvpacked_func = _attention
    flash_attn.flash_attn_varlen_qkvpacked_func = _variable_attention


def _inference(weights):
    # These four branches are only used by the representation loss in training.
    return {k: v for k, v in weights.items()
            if not k.startswith(("teacher.", "alignment_teacher.", "projector.", "alignment_loss."))}


def _check_frozen(torch, base, trained):
    """Reject a different backbone, changed normalisation statistics or a trained head."""
    restored = {}
    for key, value in trained.items():
        if key.endswith((".lora_A", ".lora_B")):
            continue
        name = key.replace(".base.weight", ".weight").replace(".base.bias", ".bias")
        if name in restored:
            raise ValueError("duplicate base weight in the TORA adapter")
        restored[name] = value
    if restored.keys() != base.keys():
        raise ValueError("the TORA adapter and base model have different layers")
    for key, v in base.items():
        if v.dtype != restored[key].dtype or not torch.equal(v, restored[key]):
            raise ValueError(f"TORA changed outside the adapter at {key}")


def _check_lora(torch, saved, live):
    """A successful load must actually move beyond the identity initialisation."""
    if not saved or saved.keys() != live.keys():
        raise ValueError("missing or extra LoRA tensors")
    for k, v in saved.items():
        if (not torch.isfinite(v).all() or v.dtype != live[k].dtype
                or not torch.equal(v, live[k])):
            raise ValueError(f"adapter did not load exactly at {k}")
    active = 0
    for k, b in live.items():
        if ".lora_B" in k:
            a = live.get(k.replace(".lora_B", ".lora_A"))
            if a is None or b.ndim != 2 or a.ndim != 2 or b.shape[1] != a.shape[0]:
                raise ValueError("unpaired LoRA weights")
            if torch.count_nonzero(a) and torch.count_nonzero(b):
                active += 1
    if not active:
        raise ValueError("no active low-rank update in this adapter")
    print(f"Verified LoRA · {len(saved)} tensors · {active} active projections", flush=True)


def _adapt(torch, model, method, adapter, base):
    """Apply trusted architecture-specific checkpoints on the host, before inference."""
    raw = torch.load(adapter, map_location="cpu", weights_only=False)
    if method == "garf":
        from peft import get_peft_model_state_dict

        # The actual rank, scaling and target layers come from the GARF file.
        if "lora_config" not in raw or not hasattr(model, "enable_lora"):
            raise ValueError("expected a GARF LoRA checkpoint and a compatible GARF checkout")
        model.enable_lora(str(adapter))
        live = get_peft_model_state_dict(model.denoiser)
        _check_lora(torch, raw["state_dict"], live)
    elif method == "tora":
        from omegaconf import OmegaConf
        from tora.utils.lora_setup import apply_lora_from_cfg, set_enabled

        # Full checkpoints may contain teacher weights. Only a frozen backbone
        # plus this specific six-block sampling recipe is supported.
        trained = _inference(raw["state_dict"])
        _check_frozen(torch, base, trained)
        cfg = OmegaConf.create(dict(lora=dict(enabled=True, r=128, alpha=256, dropout=.1,
                                             last_n_blocks=6, train_head=False, active=True)))
        apply_lora_from_cfg(cfg, model, freeze=False)
        model.load_state_dict(trained, strict=True)
        set_enabled(model, True)

        def updates(weights):
            return {k: v for k, v in weights.items() if k.endswith((".lora_A", ".lora_B"))}

        _check_lora(torch, updates(trained), updates(model.state_dict()))
    else:
        raise ValueError("this method has no supported adapter")


def _load(torch, repo, checkpoint, method, device, adapter=None):
    import hydra
    from omegaconf import OmegaConf

    if method == "garf":
        if not OmegaConf.has_resolver("getIndex"):
            OmegaConf.register_new_resolver("getIndex", lambda items, i: items[i])
        directory, name = "configs", "app"
    else:
        directory, name = "config", "sample"
    with hydra.initialize_config_dir(version_base=None, config_dir=str(repo / directory)):
        cfg = hydra.compose(config_name=name)
        if method == "tora":
            # Teacher weights are a training aid. No download or teacher at inference.
            cfg.model.use_repa = False
            cfg.model.teacher = cfg.model.projector = cfg.model.alignment_loss = None
            cfg.model.anchor_free = False
        model = hydra.utils.instantiate(cfg.model)
    # Full Lightning checkpoints contain non-tensor state. Only run with
    # explicitly supplied trusted checkpoints, in a separate Python process.
    weights = torch.load(checkpoint, map_location="cpu", weights_only=False)["state_dict"]
    if method == "garf":
        weights = {k.replace("adjacency_model.", "feature_extractor."): v
                   for k, v in weights.items()}
    else:
        weights = _inference(weights)
    model.load_state_dict(weights, strict=True)
    if adapter is not None:
        _adapt(torch, model, method, adapter, weights)
    model = model.eval().to(device)
    if device.type == "cpu":
        import spconv.pytorch as spconv

        for layer in model.modules():
            if isinstance(layer, spconv.SubMConv3d):
                # spconv's CPU kernel cannot fuse bias. The unfused route
                # adds it afterwards. Norms and dropout stay in eval mode.
                layer.algo = spconv.ConvAlgo.Native
                if layer.bias is not None:
                    layer.training = True
    return model


def _clouds(data, ids):
    # Both releases use a fixed budget per object. Use the same area split
    # across the two arms and give even the smallest fragment a representation.
    areas = data["areas"][ids]
    sizes = 20 + np.floor((5000-20*len(ids)) * areas / areas.sum()).astype(int)
    sizes[areas.argmax()] += 5000 - sizes.sum()
    samples = [data[f"s{i}"][:n] for i, n in zip(ids, sizes)]
    points = [s[:, :3].astype(float) for s in samples]
    centres = np.array([p.mean(0) for p in points])
    return sizes, [p-c for p, c in zip(points, centres)], centres, np.vstack(samples)[:, 3:]


def _garf(torch, model, batch, points, sizes, unit):
    from scipy.spatial.transform import Rotation

    # The fracture encoder sees each fragment at its own scale. The denoiser
    # sees their relative sizes in a single common reference frame.
    device = batch["points_per_part"].device
    scale = np.array([np.abs(p).max() for p in points])
    batch["pointclouds"] = torch.as_tensor(
        np.vstack([p/s for p, s in zip(points, scale)]), dtype=torch.float32,
        device=device).unsqueeze(0)
    pad = batch["points_per_part"].shape[1]
    batch["graph"] = torch.ones((1, pad, pad), device=device)
    valid = batch["points_per_part"] > 0
    ref = torch.arange(len(points), device=device) == int(sizes.argmax())
    scaled = torch.as_tensor(scale/unit, device=device, dtype=torch.float32)[:, None]
    q = Rotation.random(len(points)).as_quat()[:, [3, 0, 1, 2]]
    state = torch.randn(len(points), 7, device=device)
    state[:, 3:] = torch.as_tensor(q, device=device)
    identity = torch.tensor([0., 0., 0., 1., 0., 0., 0.], device=device)
    state[ref] = identity
    scheduler = model.val_noise_scheduler
    with torch.autocast("cuda", dtype=torch.float16, enabled=device.type == "cuda"):
        latent = model.feature_extractor(batch)["point"]
        latent["batch"] = latent["batch"].clone()
        for steps in (1, 20):
            scheduler.set_timesteps(steps)
            for t in scheduler.timesteps:
                pred = model.denoiser(x=state, latent=latent, part_valids=valid,
                                       timesteps=t.repeat(len(points)).to(state.device),
                                       ref_part=ref, scale=scaled)["pred"]
                state = scheduler.step(pred, t, state).prev_sample
                state[ref] = identity.to(state.dtype)
    values = state.float().cpu().numpy()
    r = Rotation.from_quat(values[:, [4, 5, 6, 3]]).as_matrix()
    return [pose(rot, t*unit) for rot, t in zip(r, values[:, :3])]


def _tora(torch, model, batch, points, sizes, unit, free_anchor=False, anchor_offset_mm=None):
    device = batch["points_per_part"].device
    mask = np.repeat(np.arange(len(points)) == sizes.argmax(), sizes)
    cloud = np.vstack(points)
    if anchor_offset_mm is not None:
        # Keep the centred source points for the later rigid fit.
        cloud[mask] += np.asarray(anchor_offset_mm)
    x = torch.as_tensor(cloud/unit, device=device, dtype=torch.float32)[None]
    if free_anchor:
        mask[:] = False
    anchor = torch.as_tensor(mask, device=device)[None]
    # This API calls its clamped reference 'gt'. Only a centred piece or
    # an estimate from GARF is supplied. The intact object is unknown.
    batch.update(pointclouds=x, pointclouds_gt=torch.where(anchor[..., None], x, 0.),
                 anchor_indices=anchor, scales=torch.tensor([.5], device=device))
    latent = model._encode(batch)
    y = model.sample_rectified_flow(batch, latent)[0].float().cpu().numpy().astype(float)
    chunks = np.split(y * unit, sizes.cumsum()[:-1])
    return [fit_points(p, q) for p, q in zip(points, chunks)]


def _single(torch, repo, checkpoint, method, data, jobs, device, adapter=None):
    model = _load(torch, repo, checkpoint, method, device, adapter)
    predict = _garf if method == "garf" else _tora
    with torch.no_grad():
        for job in jobs:
            _seed(torch, job["seed"])
            sizes, points, centres, normals = _clouds(data, job["ids"])
            counts = np.pad(sizes, (0, max(0, 20 - len(sizes))))
            batch = dict(points_per_part=torch.as_tensor(counts, device=device)[None],
                         pointclouds_normals=torch.as_tensor(
                             normals, device=device, dtype=torch.float32)[None])
            kwargs = {}
            if method == "tora":
                kwargs.update(free_anchor=job.get("free_anchor", False),
                              anchor_offset_mm=job.get("anchor_offset_mm"))
            poses = predict(torch, model, batch, points, sizes, job["unit_mm"], **kwargs)
            for transform, centre in zip(poses, centres):
                transform[:3, 3] -= transform[:3, :3] @ centre
            yield poses, [0] * len(poses)


def _moca(torch, repo, checkpoint, data, jobs, device):
    import trimesh
    import demo

    api = demo.B
    parts = [(str(i), trimesh.Trimesh(data[f"v{i}"] / 1000., data[f"f{i}"], process=False))
             for i in jobs[0]["ids"]]
    encoder = repo / "third_party" / "Hunyuan3D-2"
    vae = encoder / "weights" / "hunyuan3d-vae-v2-0-withencoder" / "model.fp16.safetensors"
    if not vae.is_file():
        raise FileNotFoundError(f"install the MOCA ShapeVAE at {vae}")
    with tempfile.TemporaryDirectory(prefix="flow-pile-") as tmp:
        root = Path(tmp)
        centres = demo.write_dataset(root, parts)
        demo.build_caches(root, "MOCA_main")
        cfg = api.load_cfg(repo / "config", "MOCA_main", data_root=str(root), dataset=demo.DATASET,
                           objects_per_collection=1, hunyuan_root=str(encoder), hunyuan_vae=str(vae),
                           max_parts=max(100, len(parts)),
                           extra_overrides=["data.stable_poses.apply_to_val=false"])
        model = api.load_model(cfg, str(checkpoint), device, sampling_steps=50)
        for job in jobs:
            _seed(torch, job["seed"])
            pack = api.build_or_load_collections(
                cfg, root / f'pile-{job["seed"]}.pt', dataset=demo.DATASET,
                objects_per_collection=1, num_collections=1, seed=job["seed"])
            scenes = api.unpack_collections(pack)
            ((key, scene),) = scenes.items()
            if scene.n_parts != len(parts):
                raise ValueError("MOCA changed the number of fragments")
            inputs = demo.mesh_to_input_frame(root, scene, centres)
            res = api.run_moca(model, pack, scenes, device, seed=job["seed"],
                               group_threshold=api.GROUP_THRESHOLD)[key]
            poses = []
            for i, (r, t) in enumerate(inputs):
                a = np.asarray(res["R_raw"][i], float)
                b = np.asarray(res["t_raw"][i], float) * float(scene.coord_unscale)
                poses.append(pose(a @ r, (a @ t + b) * 1000.))
            _, labels = np.unique(np.asarray(res["labels"]), return_inverse=True)
            yield poses, labels.reshape(-1).tolist()


def main(repo, checkpoint, request, output):
    sys.path.insert(0, str(repo))
    import torch

    spec = json.loads(request.read_text(encoding="utf8"))
    device = torch.device(spec["device"])
    if device.type == "cpu":
        _cpu_attention()
    elif not torch.cuda.is_available():
        raise RuntimeError("no visible CUDA device. Try --device cpu in the same environment")
    jobs = spec["jobs"]
    method = spec["method"]
    _seed(torch, jobs[0]["seed"])
    with np.load(request.with_suffix(".npz"), allow_pickle=False) as data, output.open(
            "x", encoding="utf8") as file:
        runs = (_moca(torch, repo, checkpoint, data, jobs, device) if method == "moca" else
                _single(torch, repo, checkpoint, method, data, jobs, device, spec.get("adapter")))
        for i, (poses, labels) in enumerate(runs, 1):
            result = dict(poses=[p.tolist() for p in poses], groups=labels)
            print(json.dumps(result, allow_nan=False), file=file, flush=True)
            print(f"{method.upper()} {i}/{len(jobs)}", flush=True)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
