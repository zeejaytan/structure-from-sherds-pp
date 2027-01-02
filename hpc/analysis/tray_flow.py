"""Use a host-owned installation. Request files cannot supply code or weight paths."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess

from sherd_fit.flow_profiles import PROFILES, model_request
from sherd_fit.intake import digest
from sherd_fit.predict import predict
from sherd_fit.record import dump


@contextmanager
def _environment(config, output):
    cache = Path(os.environ.get("TMPDIR", "/tmp"))/("sherd-models-"+output.parent.name)
    paths = [str(Path.cwd()), *config.get("extra_python", [])]
    updates = dict(PYTHONPATH=os.pathsep.join(paths), HF_HUB_OFFLINE="1", WANDB_MODE="disabled",
                   XDG_CACHE_HOME=str(cache), TORCHINDUCTOR_CACHE_DIR=str(cache/"torch"),
                   TRITON_CACHE_DIR=str(cache/"triton"), TORCH_CUDA_ARCH_LIST="8.0;8.6;8.9;9.0")
    if config.get("cuda_home"):
        updates.update(CUDA_HOME=config["cuda_home"],
                       PATH=str(Path(config["cuda_home"])/"bin")+os.pathsep+os.environ["PATH"])
    if config.get("hf_home"):
        updates["HF_HOME"] = config["hf_home"]
    before = {k: os.environ.get(k) for k in updates}
    try:
        os.environ.update(updates)
        yield
    finally:
        for k, v in before.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _installation(path, names):
    if not path.is_file():
        raise ValueError("model installation is missing on the compute host")
    config = json.loads(path.read_text(encoding="utf-8-sig"))
    if config.get("schema") != "sherd-fit/installation-1":
        raise ValueError("unsupported model installation")
    result = {}
    for name in names:
        method = name.removesuffix("-lora")
        cfg = config.get(method)
        if not cfg:
            raise ValueError(f"{name} has no installation on this host")
        if method not in result:
            rev = subprocess.check_output(["git", "-C", cfg["repo"], "rev-parse", "HEAD"],
                                          text=True).strip()
            if rev != cfg["revision"]:
                raise ValueError(f"the installed {method} source revision changed")
            result[method] = cfg
    return result


def run_predictions(run, request, source, units, review, workers, update):
    """Share the comparison with predict. Never fit one branch on another's poses."""
    if model_request(**request) != request:
        raise ValueError("invalid model comparison")
    profile = PROFILES[request["models"]]
    installation = run.parents[1]/"inputs"/"sherd-fit"/"models-v1.json"
    config = _installation(installation, profile.models)
    out = run/"out"/"predictions"
    out.mkdir()
    paths = []
    labels = {}
    for name in profile.models:
        method = name.removesuffix("-lora")
        context = profile.context_for(name)
        cfg = config[method]
        update("Running "+name.upper().replace("-LORA", " + LoRA"))
        has_adapter = name.endswith("-lora")
        adapter = cfg["adapter"] if has_adapter else None
        expected = cfg["adapter_sha256"] if has_adapter else None
        # Check against the trusted installation before loading a checkpoint.
        if (digest(Path(cfg["checkpoint"])) != cfg["checkpoint_sha256"]
                or (adapter and digest(Path(adapter)) != expected)):
            raise ValueError(f"the installed weights changed for {name}")
        sort_with = (out/"moca"/"flow.json"
                     if context == "sorted" and method != "moca" else None)
        anchor = (out/"garf-lora"/"flow.json"
                  if context == "centred" and method == "tora" else None)
        local = context in ("local", "sections")
        with _environment(cfg, out):
            record = predict(source, out/name, units=units, review=review, workers=workers,
                             method=method, python=cfg["python"], repo=cfg["repo"],
                             checkpoint=cfg["checkpoint"], adapter=adapter, seed=101,
                             draws=request["draws"], window=5 if local else 16, sections=context == "sections",
                             neighbours=local, explore=context == "explore",
                             free_anchor=context == "free",
                             sort_with=sort_with, anchor_from=anchor, progress=update)
        if record["adapter_sha256"] != expected or record["checkpoint_sha256"] != cfg["checkpoint_sha256"]:
            raise ValueError("model installation changed during inference")
        path = out/name/"flow.json"
        labels[name] = dict(source=cfg["revision"], sha256=digest(path), context=context,
                            base=record["checkpoint_sha256"], adapter=record["adapter_sha256"],
                            windows=len(record["predictions"]))
        if anchor:
            if record["anchor_sha256"] != labels["garf-lora"]["sha256"]:
                raise ValueError("the centre estimate belongs to a different GARF prediction")
            labels[name]["anchor_sha256"] = record["anchor_sha256"]
        paths.append(path)
    dump(run/"keep"/"predictions.json", dict(settings=request, models=labels))
    return paths
