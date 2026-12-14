# A tray of scans to reviewable reassemblies

**Prior work searched:** GitHub Structure-from-Sherds++ https://github.com/SeongJong-Yoo/structure-from-sherds-pp, local fork a7bfa9f and preprocessing e43c1459, https://arxiv.org/html/2502.13986v1 (sections V-C/D/F), geometric fracture matching https://www.geometrie.tuwien.ac.at/geom/ig/pottmann/oldpub/2006/hfghp_fracture_06/hfghp_fracture_06.html (2026-12-15).

**Answers:** S5

The user wants a working tool. One piece per metric 3D scan, no names carrying vessel identity into matching, no complete-object dimensions. Prioritise groups a person can inspect and take apart. A plausible wrong join across pots is worse than a loose piece. Never claim that all original material is present on the strength of a fit.

The shipped beam settings are sensitive to the size of the mix. Keep the reference chain intact. Investigate geometry on both lips of a break, complementary contact along it, multiple consistent neighbours and a single rigid placement per sherd. Resolve conflicts across the whole tray. Leave unsupported pieces loose. Keep this separate from the reference scorer and its licensed inputs. Preserve scan identity and scale through export.

Test with fresh per-piece rigid transformations and anonymous input order. Include real mixed scans, missing sherds, similar shapes and a disjoint validation set. Score after freezing each result. Hold Pot A as the in-batch control. Charge splits in whole-pot scoring and report sound partial joins separately. Use 7.07% of the reference vessel size and explicit angular checks. No ground-truth selection for output. Inspect before/after and multiple views. Accession, fitting, export and review form one end-to-end ticket.
