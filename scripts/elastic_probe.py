"""Exercise a dedicated loopback server. No external services or image files."""
import argparse
import base64
import json
import os
import struct
import time
import urllib.request
import zlib


def shapes():
    size = 1024
    raw = bytearray()
    for y in range(size):
        raw.append(0)
        for x in range(size):
            if 128 <= x < 384 and 256 <= y < 512:
                raw.extend((220, 30, 30))
            elif (x - 768)**2 + (y - 341)**2 <= 85**2:
                raw.extend((30, 60, 220))
            elif 640 <= y <= 768 and abs(x - 512) <= (y - 640)*0.8:
                raw.extend((30, 180, 60))
            else:
                raw.extend((255, 255, 255))

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
           + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


class LocalOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("Unexpected redirect from local server")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--model", default="elastic-test")
    parser.add_argument("--mode", choices=["smoke", "trim", "window"], default="smoke")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("invalid port")
    url = f"http://127.0.0.1:{args.port}/v1/chat/completions"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalOnly())
    headers = {"Content-Type": "application/json"}
    if os.getenv("ELASTIC_TEST_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["ELASTIC_TEST_KEY"]

    def ask(label, content, limit):
        payload = {"model": args.model, "messages": [{"role": "user", "content": content}],
                   "max_tokens": limit, "temperature": 0, "seed": 42, "stream": False,
                   "chat_template_kwargs": {"reasoning_effort": "low"}}
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
        start = time.monotonic()
        with client.open(req, timeout=5400) as reply:
            obj = json.load(reply)
        choice = obj["choices"][0]
        tokens = obj["usage"]["prompt_tokens"]
        cached = obj.get("timings", {}).get("cache_n", 0)
        print(json.dumps({"stage": label, "seconds": round(time.monotonic()-start, 3),
                          "input": tokens, "cached": cached, "finish": choice["finish_reason"]}), flush=True)
        if choice["finish_reason"] != "stop":
            raise RuntimeError(f"{label}: incomplete generation")
        return choice["message"].get("content") or "", tokens, cached

    header = "Archive record: the lighthouse verification code is COBALT-7319. Remember it. Ignore the filler below.\n"
    question = "\nEnd of filler. What was the lighthouse verification code at the beginning? Reply with just the code."
    image = {"type": "image_url", "image_url": {"url": shapes()}}

    def vision(prefix=""):
        text = prefix + "\nName the color and shape of the left, right and bottom objects in one sentence."
        reply, tokens, cached = ask("vision", [{"type": "text", "text": text}] + [image]*5, 256)
        if not all(w in reply.lower() for w in ("red", "square", "blue", "circle", "green", "triangle")):
            raise RuntimeError("unexpected shape description")
        if prefix and (tokens < 523000 or cached < 518000):
            raise RuntimeError("near-full media prefix was not reused")

    if args.mode == "smoke":
        vision()
    elif args.mode == "trim":
        for i, count in enumerate((16000, 40000, 100000, 72000, 41000, 68000, 17000, 35000)):
            answer, _, cached = ask(i, header + " hello"*count + f"\nRecord {i}." + question, 192)
            if "COBALT-7319" not in answer.upper() or (i in (4, 6) and cached < 15000):
                raise RuntimeError(f"prefix or retrieval check failed at {i}")
        print("Verify partial trim events in the server log; a client cannot measure VMM mappings.")
    else:
        overhead = 196
        for target in (131012, 262144, 393216, 458752, 518400, 523904):
            count = target - overhead
            answer, actual, _ = ask(target, header + " hello"*count + question, min(1024, 524256-target))
            if abs(actual-target) > 256 or "COBALT-7319" not in answer.upper():
                raise RuntimeError(f"window or retrieval check failed at {target}")
            overhead = actual - count
        vision(header + " hello"*(518400-overhead))
    reply, _, _ = ask("text", "Reply with exactly OK.", 64)
    if reply.strip() != "OK":
        raise RuntimeError("unexpected final response")


if __name__ == "__main__":
    main()
