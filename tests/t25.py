"""Ask the browser itself how much picture memory the Plan Room takes on first load (its own memory report)."""
from drive import *
import json, re, sys
ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--enable-gpu-rasterization"]
def dump(b, pg, tag):
    b.start_tracing(page=pg, categories=["disabled-by-default-memory-infra"])
    cdp = b.new_browser_cdp_session()
    try: cdp.send("Tracing.requestMemoryDump", {"levelOfDetail": "detailed"})
    except Exception as e: print("dump request:", str(e)[:120])
    time.sleep(1.5)
    data = json.loads(b.stop_tracing())
    tot = {}
    for ev in data.get("traceEvents", []):
        if ev.get("ph") != "v": continue
        for name, a in ev.get("args", {}).get("dumps", {}).get("allocators", {}).items():
            size = a.get("attrs", {}).get("size", {}).get("value")
            if size is None: continue
            top = "/".join(name.split("/")[:2])
            if re.match(r"(cc/tile_memory|cc/resource_memory|gpu/shared_images|gpu/gr_shader|skia/gpu_resources|gpu/discardable|discardable$|cc/image_memory|gpu/gl|blink_gc|skia/sk_resource|gpu/transfer_cache|gpu/vulkan|gpu/dawn)", top) and name.count("/") <= 2:
                tot[top] = max(tot.get(top, 0), 0) + int(size, 16)
    keep = {k: round(v / 1048576) for k, v in tot.items() if v > 3 * 1048576}
    print(f"{tag:30s}", keep)
with sync_playwright() as p:
    b = p.chromium.launch(args=ARGS); pg = b.new_context(viewport={"width": 1536, "height": 864}, device_scale_factor=1.25, color_scheme="dark").new_page()
    pg.goto(URL); settle(pg, 2.5); dump(b, pg, "app open, no project")
    pg.get_by_placeholder("Riverside Commons Tenant Fit-Out").fill("Big sheets"); pg.get_by_role("button", name="Create").click(); settle(pg)
    pg.locator('input[type="file"]').first.set_input_files(f"{S}/testset6.pdf"); settle(pg, 3)
    pg.get_by_role("button", name=re.compile("Index 3 sheets")).click(); settle(pg, 6); time.sleep(4)
    dump(b, pg, "plan room, FIRST load")
    pg.get_by_role("tab", name="Daily Report").first.click(); settle(pg, 2); time.sleep(1)
    pg.get_by_role("tab", name="Plan Room").first.click(); settle(pg, 2); time.sleep(4)
    dump(b, pg, "plan room, AFTER coming back")
    b.close()
