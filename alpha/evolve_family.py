"""One discovery-only Qwen proposal and independent critique. No promotion."""
from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time

import numpy as np
import pandas as pd

from events.run_qwen import BASE, MODELS, digest
from .families import FAMILY_COLS
from .joint_model import SHARED_VALUE
from .language import parse, evaluate
from .mining import BINARY, ROLLING, UNARY


MODEL = "Qwen3-8B-Q4_K_M.gguf"
DISCOVERY_END = pd.Timestamp("2025-06-30")
REVIEW = ("delay_decay", "value_or_crowding", "split_or_scale")
# Experimental filters from the four-family design. Never used for live signals.
PERSISTENCE = REDUNDANCY = .70


class WeightMismatch(ValueError):
    """An invalid model stops the batch, independently of candidate rejection."""


def compile_formula(family, formula, replace=None):
    """Restrict every leaf, including inputs nested inside rolling operators."""
    if family not in FAMILY_COLS:
        raise ValueError("unknown family")
    columns = FAMILY_COLS[family]
    if replace is not None and replace not in columns:
        raise ValueError("replacement outside family")
    names = {k.lower(): k for k in columns}
    tree = parse(formula, names)
    leaves = []

    def visit(node, depth):
        if depth > 9:
            raise ValueError("excessive depth")
        if isinstance(node, str):
            leaves.append(names[node])
            return
        if not isinstance(node, tuple) or node[0] not in UNARY | BINARY | ROLLING:
            raise ValueError("operator or scalar not allowed")
        for child in node[1:3 if node[0] in BINARY else 2]:
            visit(child, depth + 1)

    visit(tree, 0)
    if not 2 <= len(leaves) <= 5:
        raise ValueError("expected 2 to 5 family inputs")
    if replace in SHARED_VALUE and not set(leaves) <= SHARED_VALUE:
        raise ValueError("shared replacement requires shared inputs")
    return tree, sorted(set(leaves))


def _calculate(tree, leaves, data, support):
    fields = {k.lower(): data[k] if support is None else data[k].where(support) for k in leaves}
    values = evaluate(tree, fields)
    return values if support is None else values.where(support)


def materialize(record, data, support=None):
    """Revalidate names and channel permissions even on frozen replay."""
    if record["accepted"] is not True or record["promoted"] is not False:
        raise ValueError("not an offline candidate")
    tree, leaves = compile_formula(record["family"], record["formula"], record["replace"])
    if record["inputs"] != leaves:
        raise ValueError("changed dependencies")
    return _calculate(tree, leaves, data, support)


def _correlation(a, b, absolute=False):
    common = a.notna() & b.notna()
    x, y = [z.where(common).rank(axis=1) for z in (a, b)]
    daily = x.corrwith(y, axis=1)
    mean = (daily.abs() if absolute else daily).mean()
    return (float(mean) if np.isfinite(mean) else None), int(daily.count())


def _screen(record, data, support, end):
    family, formula = record["family"], record["formula"]
    tree, leaves = compile_formula(family, formula)
    record["inputs"] = leaves
    x = _calculate(tree, leaves, data, support).loc["2024-01-01":end]
    persistence, days = _correlation(x, x.shift(5))
    corr, counts = {}, {}
    for name in FAMILY_COLS[family]:
        y = data[name].where(support).loc[x.index]
        corr[name], counts[name] = _correlation(x, y, absolute=True)
    record["gates"] = dict(autocorrelation_5=persistence, autocorrelation_days=days,
                           family_mean_abs_rank_corr=corr, correlation_days=counts,
                           min_persistence=PERSISTENCE, replace_at=REDUNDANCY)
    if persistence is None or None in corr.values():
        raise ValueError("undefined rank correlation")
    if persistence < PERSISTENCE:
        raise ValueError("insufficient five-session persistence")
    closest = max(corr, key=corr.get)
    if corr[closest] >= REDUNDANCY:
        record["replace"] = closest
        compile_formula(family, formula, closest)


def _discovery(diagnosis, data, support):
    end = pd.Timestamp(diagnosis["end"])
    if not pd.Timestamp("2024-01-01") <= end <= DISCOVERY_END:
        raise ValueError("outside discovery")
    if (not support.index.is_monotonic_increasing or not support.index.is_unique
            or support.index.max() > DISCOVERY_END or any(
                not v.index.equals(support.index) or not v.columns.equals(support.columns)
                for v in data.values())):
        raise ValueError("unaligned or future discovery inputs")
    allowed = ("target_family", "end", "family_blame", "trap_profile", "delay_decay", "yearly_stability")
    raw = json.dumps({k: diagnosis[k] for k in allowed}, ensure_ascii=False,
                     default=lambda v: v.item() if isinstance(v, np.generic) else str(v))
    # A diagnosis with no valid mistakes has undefined medians. Preserve those gaps.
    summary = json.loads(raw, parse_constant=lambda _: None)
    for date in re.findall(r'(?<!\d)20\d{2}-\d{2}-\d{2}', raw):
        if pd.Timestamp(date) > end:
            raise ValueError("future discovery record")
    for year in re.findall(r'"year"\s*:\s*"?(\d{4})|"(20\d{2})"\s*:', raw):
        if int(year[0] or year[1]) > end.year:
            raise ValueError("future discovery year")
    signal_end=pd.Timestamp(diagnosis["signal_end"])
    if (end!=support.index[-1] or signal_end!=support.index[-26]):
        raise ValueError("unsettled discovery signals")
    summary["signal_end"]=str(signal_end.date())
    return summary, signal_end


def _grammar(columns):
    # The same window vocabulary as alpha.evolve, with no parent alias.
    return r'''
root ::= term op term
term ::= "rank(" field ")" | "rank(" rolling "(" field "," days "))" | "ts_rank(" field "," days ")"
rolling ::= "mean" | "stddev" | "decay_linear" | "delta" | "ts_min" | "ts_max"
op ::= "*" | "-" | "+"
days ::= "5" | "10" | "20" | "60" | "120"
field ::= '''.lstrip() + " | ".join(json.dumps(k) for k in columns)


def _write(path, payload):
    with path.open("x", encoding="utf8") as f:
        json.dump(payload, f, indent=2, allow_nan=False, ensure_ascii=False)


@contextmanager
def _server(folder):
    """Verified local weights, no proxy/redirects or inherited service secrets."""
    model = BASE / MODEL
    if digest(model) != MODELS[MODEL]:
        raise WeightMismatch("weight hash mismatch")
    binary = BASE / "runtime" / "llama-server.exe"
    allowed = {"SYSTEMROOT", "USERPROFILE", "PATH", "TEMP", "TMP", "WINDIR", "COMSPEC",
               "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "HOMEDRIVE",
               "HOMEPATH", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update(LLM_LOCAL_ONLY="1", DO_NOT_TRACK="1", OTEL_SDK_DISABLED="true")
    host = "127.0.0.1"
    with socket.socket() as sock:
        sock.bind((host, 0))
        port = sock.getsockname()[1]
    args = [str(binary), "-m", str(model), "-ngl", "28", "-c", "4096", "-np", "1",
            "--host", host, "--port", str(port), "-a", "qwen3-local", "--device", "Vulkan0",
            "--reasoning", "off", "--no-webui"]

    def request(payload=None):
        conn = http.client.HTTPConnection(host, port, timeout=1 if payload is None else 180)
        try:
            if payload is None:
                conn.request("GET", "/health")
            else:
                conn.request("POST", "/v1/chat/completions", json.dumps(payload).encode(),
                             {"Content-Type": "application/json"})
            with conn.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"local llama-server returned {response.status}")
                return json.load(response)
        finally:
            conn.close()

    def ask(tag, prompt, **options):
        # Every call begins with a single fresh user message. Never pass the proposal dialogue.
        req = dict(model="qwen3-local", messages=[dict(role="user", content=prompt + " /no_think")],
                   temperature=0, seed=42, max_tokens=600, cache_prompt=False,
                   chat_template_kwargs={"enable_thinking": False}, **options)
        answer = request(req)
        _write(folder / (tag + ".json"), dict(request=req, response=answer))
        choice = answer["choices"][0]
        if choice["finish_reason"] != "stop":
            raise ValueError("incomplete " + tag)
        return choice["message"]["content"].strip()

    with (folder / "server.log").open("x") as log:
        proc = subprocess.Popen(args, cwd=binary.parent, env=env, stdout=log, stderr=log,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(90):
                if proc.poll() is not None:
                    raise RuntimeError("local model exited, see server.log")
                try:
                    request()
                    break
                except OSError:
                    time.sleep(1)
            else:
                raise TimeoutError("local model startup")
            yield ask
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def propose(diagnosis, data, support, folder):
    summary, end = _discovery(diagnosis, data, support)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    family = summary["target_family"]
    record = dict(family=family, formula=None, replace=None, accepted=False, promoted=False,
                  gates=None, red_team=None, reason="no eligible assignment")
    # Reserve the single trial before any inference. An incomplete attempt stays visible.
    _write(folder / "history.json", [summary])
    if family is not None:
        columns = FAMILY_COLS[family]
        record.update(model=MODEL, weight_hash=MODELS[MODEL])
        prompt = ("Propose exactly one new " + family + " feature for a 20-session return model "
                  "entering two sessions after the signal. Address the discovery mistakes. "
                  "Combine two different listed signals. Prefer stable cross-sectional ranks. "
                  "Return only an expression. Allowed inputs: " + ", ".join(columns) +
                  ". Discovery aggregates: " + json.dumps(summary, ensure_ascii=False))
        try:
            with _server(folder) as ask:
                record["formula"] = ask("proposal", prompt, grammar=_grammar(columns))
                compile_formula(family, record["formula"])
                critique = ("Independently challenge this feature for 20-session relative returns: "
                            + record["formula"] + ". Give three distinct testable failure modes, "
                            "one each for entry delay decay, a value trap or crowding, and a "
                            "split or scale artifact. JSON only. Do not invent observations.")
                schema = dict(type="object", required=list(REVIEW), additionalProperties=False,
                              properties={k: dict(type="string") for k in REVIEW})
                fmt = dict(type="json_schema", json_schema=dict(name="red_team", strict=True, schema=schema))
                review = json.loads(ask("red_team", critique, response_format=fmt))
            if (not isinstance(review, dict) or set(review) != set(REVIEW)
                    or len({v.strip() for v in review.values() if isinstance(v, str) and v.strip()}) != 3):
                raise ValueError("incomplete independent critique")
            record["red_team"] = review
            _screen(record, data, support, end)
        except WeightMismatch:
            raise
        except ValueError as exc:
            record["reason"] = str(exc)
        else:
            record.update(accepted=True, reason="eligible for paired evaluation only")
    _write(folder / "result.json", record)
    return record
