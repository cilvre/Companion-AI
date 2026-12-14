"""Generate a demo-companion portrait via the app's validated Qwen workflow.

No LoRA is loaded, so no identity trigger phrase is involved. Mirrors
app/image_generation/comfyui.py build_qwen_workflow (euler/simple,
steps 25, cfg 3.1, AuraFlow shift 3.1) against the live ComfyUI.
"""
import json, sys, time, urllib.request, urllib.error, random, base64, os

ENDPOINT = "http://127.0.0.1:8189"
UNET = "split_files/diffusion_models/qwen_image_fp8_e4m3fn.safetensors"
CLIP = "qwen_2.5_vl_7b_fp8_scaled.safetensors"
VAE = "qwen_image_vae.safetensors"
NEG = (
    "(blemishes, acne, moles, freckles, wrinkles, skin imperfections,"
    " rough skin, spots:1.2), extra fingers, missing fingers,"
    " deformed hands, mutated hands, bad anatomy, cut-off fingers,"
    " multiple hands, cartoon, illustration, drawing, painting,"
    " 3d render, blurry, low resolution"
)

def post(path, payload):
    data = json.dumps(payload).encode()
    req = urllib.request.Request(ENDPOINT + path, data=data,
                                 headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=30))

def get(path):
    return urllib.request.urlopen(ENDPOINT + path, timeout=30)

def build(prompt, seed, w=1024, h=1024):
    return {
        "1": {"class_type": "UNETLoader",
              "inputs": {"unet_name": UNET, "weight_dtype": "default"}},
        "67": {"class_type": "ModelSamplingAuraFlow",
               "inputs": {"model": ["1", 0], "shift": 3.1}},
        "64": {"class_type": "CFGNorm", "inputs": {"model": ["67", 0], "strength": 1.0}},
        "10": {"class_type": "VAELoader", "inputs": {"vae_name": VAE}},
        "61": {"class_type": "CLIPLoader", "inputs": {"clip_name": CLIP, "type": "qwen_image"}},
        "60": {"class_type": "EmptyLatentImage",
               "inputs": {"width": w, "height": h, "batch_size": 1}},
        "62": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["61", 0], "text": prompt}},
        "63": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["61", 0], "text": NEG}},
        "65": {"class_type": "KSampler",
               "inputs": {"model": ["64", 0], "positive": ["62", 0], "negative": ["63", 0],
                          "latent_image": ["60", 0], "seed": seed, "steps": 25, "cfg": 3.1,
                          "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["65", 0], "vae": ["10", 0]}},
        "9": {"class_type": "SaveImage",
              "inputs": {"images": ["8", 0], "filename_prefix": "guide/demo_portrait"}},
    }

def main():
    prompt = sys.argv[1]
    out = sys.argv[2]
    seed = random.randint(1, 2**53)
    client_id = "guide-portrait"
    resp = post("/prompt", {"prompt": build(prompt, seed), "client_id": client_id})
    prompt_id = resp["prompt_id"]
    print("submitted", prompt_id, flush=True)
    for _ in range(300):
        time.sleep(2)
        hist = json.load(get("/history/" + prompt_id))
        if prompt_id in hist:
            entry = hist[prompt_id]
            status = entry.get("status", {})
            if status.get("status_str") == "error":
                print("ERROR:", json.dumps(entry.get("outputs", {}))[:500])
                sys.exit(1)
            outs = entry.get("outputs", {})
            for node in outs.values():
                for img in node.get("images", []):
                    raw = get("/view?filename=" + img["filename"] +
                              "&subfolder=" + img.get("subfolder", "") +
                              "&type=" + img.get("type", "output")).read()
                    open(out, "wb").write(raw)
                    print("saved", out, len(raw), "bytes")
                    return
    print("timeout")
    sys.exit(1)

main()
