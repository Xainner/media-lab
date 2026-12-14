import threading
from io import BytesIO
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

from media_lab import main
from media_lab.contracts import IMAGE_UPSCALE_MAX_OUTPUT_PIXELS, ImageUpscaleRequest, check_image_upscale
from media_lab.jobs import JobManager
from media_lab.mcp_guides import build_guides
from media_lab.mcp_server import OPERATIONS
from media_lab.workflows import IMAGESR_BUNDLE, IMAGESR_FILES, imagesr_ready, imagesr_workflow

REF = {"uri": "artifact://s/images/a.png", "sha256": "a" * 64}


def png(mode: str, size: tuple[int, int], color) -> bytes:
    out = BytesIO()
    Image.new(mode, size, color).save(out, "PNG")
    return out.getvalue()


def test_contract_defaults_and_bounds():
    body = ImageUpscaleRequest(image=REF)
    assert (body.scale, body.creativity) == (2, 4)
    assert ImageUpscaleRequest(image=REF, scale=1, creativity=0).scale == 1
    for bad in ({"scale": 3}, {"scale": 8}, {"creativity": 9}, {"creativity": -1}):
        with pytest.raises(ValidationError):
            ImageUpscaleRequest(image=REF, **bad)


def test_output_stays_within_32_mi_pixels():
    check_image_upscale(1448, 1448, 4)  # about 2.1 MP at x4
    check_image_upscale(2896, 2896, 2)  # about 8.4 MP at x2
    check_image_upscale(5792, 5792, 1)
    for width, height, scale in ((1449, 1449, 4), (2897, 2897, 2), (5793, 5793, 1)):
        with pytest.raises(ValueError, match=f"x{scale}"):
            check_image_upscale(width, height, scale)
    assert IMAGE_UPSCALE_MAX_OUTPUT_PIXELS == 32 * 1024 * 1024


def test_workflow_uses_the_local_bundle_and_the_official_nodes():
    graph = imagesr_workflow("job_1.png", 4, 6)
    assert graph["load"] == {"class_type": "LoadImage", "inputs": {"image": "job_1.png"}}
    assert graph["model"]["class_type"] == "LoadKandinskyImageSR"
    assert graph["model"]["inputs"] == {"model": f"/workspace/ComfyUI/models/{IMAGESR_BUNDLE}", "transformer_weights": "",
                                        "compile_vae_decoder": False}
    assert graph["upscale"] == {"class_type": "KandinskyImageSRUpscale", "inputs": {
        "imagesr_model": ["model", 0], "image": ["load", 0], "scale": "x4", "creativity": 6}}
    assert graph["save"]["class_type"] == "SaveImage" and graph["save"]["inputs"]["images"] == ["upscale", 0]
    assert imagesr_workflow("a.png", 1, 0)["upscale"]["inputs"]["scale"] == "x1"


def test_ready_needs_every_bundle_file(tmp_path):
    for name in IMAGESR_FILES:
        path = tmp_path / IMAGESR_BUNDLE / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    assert imagesr_ready(tmp_path)
    (tmp_path / IMAGESR_BUNDLE / "vae/diffusion_pytorch_model.safetensors").unlink()
    assert not imagesr_ready(tmp_path)


def manager_for(tmp_path, source: bytes, result: bytes):
    (tmp_path / "a.png").write_bytes(source)
    calls, imported = [], []
    client = SimpleNamespace(free=lambda: calls.append("free"),
                             upload_image=lambda path, name: calls.append(("upload", name)) or f"{name}.png",
                             run=lambda graph, *a: calls.append(("run", graph)) or (result, {"prompt_id": "p"}))
    manager = object.__new__(JobManager)
    manager.clients = [client]
    manager.store = SimpleNamespace(cancel_requested=lambda job: False, update_job=lambda *a, **k: None)
    manager.artifacts = SimpleNamespace(resolve=lambda uri, sha: tmp_path / "a.png",
                                        provenance=lambda uri, sha: {"prompt": "a lighthouse"},
                                        import_image=lambda session, raw, meta: imported.append((raw, meta)) or {"uri": "u"})
    manager._preview_lock = threading.Lock()
    return manager, calls, imported


def test_job_frees_the_gpu_around_the_run_and_records_provenance(tmp_path):
    manager, calls, imported = manager_for(tmp_path, png("RGB", (64, 48), "red"), png("RGB", (256, 192), "red"))
    body = ImageUpscaleRequest(image=REF, scale=4, creativity=2)
    result = manager._upscale_image("job", {"session_id": "s", "request": body.model_dump()}, 0)
    assert calls[0] == "free" and calls[-1] == "free"
    assert calls[1] == ("upload", "job_1") and calls[2][1]["upscale"]["inputs"]["scale"] == "x4"
    raw, meta = imported[0]
    assert raw == png("RGB", (256, 192), "red")  # opaque sources pass through untouched
    assert meta["operation"] == "upscale_image" and meta["workflow"] == "kandinsky_imagesr_v1"
    assert (meta["scale"], meta["creativity"], meta["source_width"], meta["alpha"]) == (4, 2, 64, "none")
    assert meta["prompt"] == "a lighthouse" and meta["source"] == REF
    assert result["data"] == {"workflow": "kandinsky_imagesr_v1", "scale": 4, "creativity": 2, "gpu": 0,
                              "generation_ms": result["data"]["generation_ms"]}


def test_job_puts_the_source_alpha_back_on_the_rgb_result(tmp_path):
    cutout = Image.new("RGBA", (32, 32), (0, 0, 255, 0))
    cutout.paste((0, 0, 255, 255), (8, 8, 24, 24))
    source = BytesIO()
    cutout.save(source, "PNG")
    manager, _, imported = manager_for(tmp_path, source.getvalue(), png("RGB", (64, 64), "blue"))
    manager._upscale_image("job", {"session_id": "s", "request": ImageUpscaleRequest(image=REF).model_dump()}, 0)
    raw, meta = imported[0]
    image = Image.open(BytesIO(raw))
    assert image.mode == "RGBA" and image.size == (64, 64) and meta["alpha"].startswith("source alpha")
    assert image.getpixel((2, 2))[3] == 0 and image.getpixel((32, 32))[3] == 255


def test_job_refuses_an_oversized_result_and_still_frees_nothing(tmp_path):
    manager, calls, _ = manager_for(tmp_path, png("RGB", (2000, 2000), "red"), b"")
    with pytest.raises(ValueError, match="x4"):
        manager._upscale_image("job", {"session_id": "s", "request": ImageUpscaleRequest(image=REF, scale=4).model_dump()}, 0)
    assert calls == []


def test_capabilities_route_and_resume(monkeypatch, tmp_path):
    assert main.capabilities()["inputs"]["references"]["upscale_image"] == {"image": {"images": [1, 1]}}
    caps = main.capabilities()["image_upscale"]
    assert caps["scales"] == [1, 2, 4] and caps["creativity"] == {"min": 0, "max": 8, "default": 4}
    assert caps["max_output_pixels"] == IMAGE_UPSCALE_MAX_OUTPUT_PIXELS and caps["keeps_alpha"] is True
    monkeypatch.setattr(main, "imagesr_ready", lambda *a: False)
    with pytest.raises(main.HTTPException) as missing:
        main.upscale_image(ImageUpscaleRequest(image=REF), None)
    assert missing.value.status_code == 422 and "not installed" in missing.value.detail
    monkeypatch.setattr(main, "imagesr_ready", lambda *a: True)
    with pytest.raises(main.HTTPException) as video:
        main.upscale_image(ImageUpscaleRequest(image={**REF, "uri": "artifact://s/videos/a.mp4"}), None)
    assert video.value.status_code == 422
    (tmp_path / "big.png").write_bytes(png("RGB", (3000, 3000), "red"))
    monkeypatch.setattr(main.artifacts, "resolve", lambda uri, sha=None: tmp_path / "big.png")
    with pytest.raises(main.HTTPException) as big:
        main.upscale_image(ImageUpscaleRequest(image=REF, scale=2), None)
    assert big.value.status_code == 422 and "x2" in big.value.detail
    submitted = []
    monkeypatch.setattr(main.jobs, "submit_upscale_image", lambda body, key, scope=None: submitted.append((body, scope)) or {"job_id": "j"})
    assert main.upscale_image(ImageUpscaleRequest(image=REF, scale=1), "k")["job_id"] == "j"
    monkeypatch.setattr(main.store, "get_job", lambda jid: {"status": "failed", "operation": "upscale_image", "session_id": "s",
                                                            "request": ImageUpscaleRequest(image=REF, scale=4).model_dump()})
    assert main.resume_job("job_old", None)["job_id"] == "j"
    assert submitted[-1][0].scale == 4 and submitted[-1][1] == "resume:job_old"


def test_mcp_exposes_the_tool_and_its_guide():
    assert any(op[:4] == ("upscale_image", "POST", "/v1/jobs/upscale-image", "create") for op in OPERATIONS)
    guides = build_guides(OPERATIONS)
    assert "upscale_image" in guides["overview"] and "Kandinsky ImageSR 2.0" in guides["workflows"]
    assert "upscale_image" in guides["workflows"] and "creativity" in guides["workflows"]
