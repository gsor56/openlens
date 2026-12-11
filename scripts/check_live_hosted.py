"""Opt-in production smoke test. Each turn uses real hosted quota; generated code is never executed."""

import argparse
import ast
import asyncio
import json
import re
import time
from pathlib import Path

import httpx
from playwright.async_api import async_playwright, expect


SITE = "https://openlens.cv"
HUB = SITE + "/architecture/"
PROMPTS = {
    "code": "Write a short complete multi-line Python function named square_sum(values) that returns the sum of squares. Include one assert example. Output just one Python code block.",
    "threejs": "generate a page using 3JS",
    "research": f"Inspect {HUB} and summarize the system topology and resource budget in three short bullets. Cite the page.",
}


async def turn(browser, endpoint, row, kind):
    report = {"model": row["id"], "kind": kind, "done": False, "ok": False, "retry": [], "sources": []}
    context = await browser.new_context(reduced_motion="reduce")
    started = None
    parts = []
    errors = []
    try:
        await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa');localStorage.setItem('openlens_seen_30b_intro','1')")
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(type(error).__name__))

        def receive(frame):
            if started is None:
                return
            event = json.loads(frame)
            kind = event.get("type")
            phase = event.get("phase")
            if phase == "model_route":
                report["actual"] = event.get("model_id")
            elif phase in {"provider_wait", "provider_retry", "provider_response", "continuation"}:
                report["retry"].append([phase, event.get("upstream_status"), event.get("retry_after_sec")])
            elif phase == "completion":
                report["finish"] = event.get("finish_reason")
            elif kind == "token":
                report.setdefault("first_text_s", round(time.monotonic() - started, 3))
                parts.append(event.get("content", ""))
            elif kind == "sources":
                report["sources"] = [{"index": item.get("index"), "url": item.get("url")} for item in event.get("sources", [])]
            elif kind == "error":
                report["error"] = event.get("message", "Stream error")[:180]
            elif kind == "done":
                report["done"] = True
                report["total_s"] = round(time.monotonic() - started, 3)

        def socket(connection):
            if connection.url.startswith(endpoint.replace("https://", "wss://") + "/ws/") and not connection.url.endswith("/presence"):
                connection.on("framereceived", receive)

        page.on("websocket", socket)
        async with page.expect_response(lambda response: response.url == endpoint + "/health" and response.ok, timeout=35000):
            await page.goto(SITE + "/chat/", wait_until="domcontentloaded")
        if await page.locator("#launch-dismiss").is_visible():
            await page.locator("#launch-dismiss").click()
        await page.locator("#model-preset").click()
        await page.locator("#model-search").fill(row["name"] if row["id"] != "fast" else "Fast CPU")
        await page.locator(f'[data-model="{row["id"]}"]').click(timeout=10000)
        if await page.locator("#auto-toggle").is_visible():
            await page.locator("#auto-toggle").uncheck()
        await page.locator("#web-toggle").set_checked(kind == "research")
        if kind == "research":
            await page.locator("#deep-toggle").check()
            await page.locator("#research-toggle").check()
        await page.locator("#prompt").fill(PROMPTS[kind])
        started = time.monotonic()
        async with page.expect_response(lambda res: res.request.method == "POST" and res.url == endpoint + "/enqueue") as enqueue:
            await page.locator("#send-button").click()
        ticket = await enqueue.value
        report["http"] = ticket.status
        if not ticket.ok:
            raise ValueError(f"Enqueue returned HTTP {ticket.status}")
        payload = ticket.request.post_data_json
        assert payload["model"] == row["id"] and payload["agent_mode"] == (kind == "research") and not payload["auto_route"]
        await expect(page.locator("#send-button")).to_have_attribute("aria-label", "Send message", timeout=350000)
        answer = "".join(parts)
        body = page.locator(".assistant .message-content").last
        report["characters"] = len(answer)
        if kind == "code":
            code = await body.locator("pre code").first.text_content(timeout=4500)
            tree = ast.parse(code)
            valid = any(isinstance(node, ast.FunctionDef) and node.name == "square_sum" and
                        any(isinstance(statement, ast.Return) for statement in ast.walk(node)) for node in ast.walk(tree))
        elif kind == "threejs":
            code = await body.locator("pre code").all_text_contents()
            valid = any(re.search(r"<!doctype html|<html\b", text, re.I) and re.search(r"</html>", text, re.I)
                        and re.search(r"WebGLRenderer|THREE\.Scene", text) for text in code)
        else:
            cited = {int(number) for number in re.findall(r"\[Source (\d+)\]", answer)}
            sources = {item["index"]: item["url"] for item in report["sources"]}
            report["excerpts"] = "excerpts from the sources read" in answer.lower()
            report["mode"] = ("excerpts_only" if answer.startswith("The model did not finish a summary.") else
                              "answer_plus_excerpts" if "(not cited by the model)" in answer else "cited_answer")
            report["topology"] = all(name in answer.lower() for name in ("github pages", "altare", "kaggle"))
            report["budget"] = bool(re.search(r"4[,.]?096|4\s*(?:GB|GiB)|125\s*%|1\.25|15[,.]?360", answer, re.I))
            valid = bool(cited and cited <= sources.keys() and HUB in sources.values() and
                         await page.locator(f'.source-chip[href="{HUB}"]').count())
        report["ok"] = bool(valid and report["done"] and report.get("actual") == row["id"] and not errors and not report.get("error"))
    except Exception as error:
        report.setdefault("error", type(error).__name__)
    finally:
        await context.close()
    return report


async def main(args):
    async with httpx.AsyncClient(timeout=15) as client:
        endpoint = (await client.get(SITE + "/config.json", params={"qa": time.time_ns()})).raise_for_status().json()["endpoint"]
        response = (await client.get(endpoint + "/health", headers={"Origin": SITE})).raise_for_status()
        if response.headers.get("access-control-allow-origin") != SITE:
            raise SystemExit("Router does not allow the current public site; no turns submitted.")
        health = response.json()
    if health["status"] != "ok":
        raise SystemExit("Router is not healthy; no turns submitted.")
    models = [row for row in health["models"] if row["id"] in (args.model or []) or
              (args.all and row["id"].startswith("nvidia:") and row.get("capability") == "chat" and row.get("ready"))]
    if not models or set(args.model or []) - {row["id"] for row in models}:
        raise SystemExit("No matching model or unknown selection; no turns submitted.")
    reports = []
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch()
        for row in models:
            result = await turn(browser, endpoint, row, args.kind) if row.get("ready") else {"model": row["id"], "ok": False, "error": "not ready"}
            reports.append(result)
            print(json.dumps(result), flush=True)
            if args.output:
                args.output.write_text(json.dumps(reports, indent=2), encoding="utf-8")
        await browser.close()
    return all(item["ok"] for item in reports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=PROMPTS)
    roster = parser.add_mutually_exclusive_group(required=True)
    roster.add_argument("--all", action="store_true", help="Exercise every currently selectable hosted chat, one at a time.")
    roster.add_argument("--model", action="append", help="Exact model ID; repeat to test multiple routes.")
    parser.add_argument("--output", type=Path)
    raise SystemExit(0 if asyncio.run(main(parser.parse_args())) else 1)
