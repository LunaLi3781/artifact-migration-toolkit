"""Render the synthetic drill results into one offline, script-free HTML page."""
from html import escape
from pathlib import PurePosixPath
from string import Template


def _pair(en, zh):
    return f'<span lang="en">{escape(en)}</span><span lang="zh">{escape(zh)}</span>'


def render(result: dict) -> str:
    snap, smoke = result["snapshot"], result["smoke"]
    count = result["modules"]
    damaged = result["detected"]["differences"]
    badges = {"changed": _pair("Changed", "内容损坏"), "missing": _pair("Missing", "文件缺失")}
    fixes = {"changed": _pair("Original quarantined, then replaced", "保留损坏副本后替换"),
             "missing": _pair("Restored from the vault", "从备份库恢复")}
    rows = []
    affected = {}
    for diff in damaged:
        path = PurePosixPath(diff["path"])
        kind = diff["kind"]
        affected[path.parts[-3]] = kind
        rows.append(f'<div class="row"><span class="tag {kind}">{badges[kind]}</span>'
                    f'<code>{escape(path.name)}</code><span>{fixes[kind]}</span></div>')
    # Group very large drills so the printed grid is still legible.
    stride = max(1, (count + 199) // 200)
    cells = []
    for start in range(0, count, stride):
        end = min(start + stride, count)
        kinds = {affected.get(f"fixture-{i:04d}") for i in range(start, end)}
        kind = "changed" if "changed" in kinds else "missing" if "missing" in kinds else "intact"
        if "changed" in kinds and "missing" in kinds:
            kind = "both"
        label = f"{start:04d}" if end == start + 1 else f"{start:04d}–{end-1:04d}"
        cells.append(f'<i class="{kind}" title="fixture {label}"></i>')
    phases = [
        ("snapshot", "Capture", "创建快照"), ("repeat_snapshot", "Repeat capture", "重复快照"),
        ("vault_check", "Audit backup", "校验备份"), ("partial_restore", "Seed one module", "恢复首个模块"),
        ("resume", "Resume migration", "继续迁移"), ("detect", "Identify differences", "检测差异"),
        ("repair_jar", "Repair JAR", "定向修复 JAR"), ("restore_pom", "Recover POM", "恢复 POM"),
        ("verify", "Check all files", "全量校验"), ("repeat_restore", "Repeat restore", "重复恢复"),
        ("java_consumer", "Run Java client", "运行 Java 客户端")]
    timings = "".join(f'<div class="time">{_pair(en, zh)}<code>{result["elapsed_ms"][key]:,.2f} ms</code></div>'
                      for key, en, zh in phases if key in result["elapsed_ms"])
    values = {
        "sid": escape(snap["snapshot"]), "modules": f"{count:,}",
        "total": f'{snap["files"]:,}', "matched": f'{result["verified"]["matched"]:,}',
        "damaged": str(len(damaged)), "reused": f'{result["resumed_files_skipped"]:,}',
        "fixed": str(result["written"]), "new_bytes": f'{result["written_bytes"]:,}',
        "size": f'{snap["bytes"]:,}', "objects": f'{snap["new_objects"]:,}',
        "checksums": f'{snap["sidecars_checked"]:,}', "unchanged": f'{snap["files"] - result["written"]:,}',
        "repeat": str(result["repeat_restore_writes"]), "version": escape(result["version"]),
        "os": escape(result["system"]), "python": escape(result["python"]),
        "date": escape(result["created_utc"].split("+")[0].replace("T", " ") + " UTC"),
        "smoke": escape(smoke["result"]) if smoke["executed"] else _pair("Skipped", "未运行"),
        "smoke_note": (_pair("A Java client used the recovered JAR on its classpath.",
                             "Java 客户端在类路径中加载了恢复后的 JAR。") if smoke["executed"] else
                       _pair("Run the drill with --java to include the Java client.",
                             "演练时带上 --java 参数即可测试 Java 调用。")),
        "cells": "".join(cells), "stride": str(stride),
        "rows": "".join(rows), "time_rows": timings,
    }
    return Template(PAGE).substitute(values)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recovery drill · Artifact Migration &amp; Recovery Toolkit</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f4f0;color:#152e33;font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main{max-width:934px;margin:auto;padding:36px 26px 32px}
header,.between,.time{display:flex;align-items:center;justify-content:space-between;gap:14px}
header{padding:0 0 24px;font-size:14px;font-weight:650;line-height:1.28}
.brand{display:flex;align-items:center;gap:11px}.mark{display:flex;align-items:end;gap:3px;flex-shrink:0}
.mark i{width:7px;background:#08745d;border-radius:2px;height:26px}.mark i:first-child{height:14px}.mark i:last-child{height:20px}
h1,h2,p{margin:0}h1{font-size:clamp(30px,5.5vw,46px);letter-spacing:-.04em;line-height:1.15;font-weight:650;margin:14px 0}
h2{font-size:20px;letter-spacing:-.02em;line-height:1.35}p{color:#50646b;font-size:14px}
code,.cap,small,.num,.tag{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-variant-numeric:tabular-nums}
.cap,small{font-size:12px;letter-spacing:.04em}.cap{font-weight:bold;text-transform:uppercase}
.hero{background:#103b3d;border-radius:18px;padding:32px 34px;color:#fff}
.hero .cap{color:#a4efd1}.hero p{color:#d1e5e5}.hero .date{color:#d1e5e5}
.metrics{display:grid;grid-template-columns:1.25fr 1fr 1fr;gap:14px;margin-top:26px;padding-top:22px;border-top:1px solid #416767}
.num{font-size:clamp(25px,4vw,36px);font-weight:650;letter-spacing:-.05em;display:block;color:#c0f9d4;line-height:1.3}
.metrics p{font-size:14px}.panel{padding:26px 30px;border:1px solid #dae2db;background:#fff;border-radius:16px;margin-top:16px}
.matrix{display:grid;grid-template-columns:repeat(20,minmax(0,1fr));gap:5px;margin:18px 0}
.matrix i,.dot{display:block;height:13px;background:#7dc9b3;border-radius:3px}
.matrix .changed,.dot.changed{background:#ca5147}.matrix .missing,.dot.missing{background:#eda438}
.matrix .both{background:linear-gradient(110deg,#ca5147 0 50%,#eda438 50%)}
.dot{display:inline-block;height:10px;width:10px;margin-right:6px}.legend{display:flex;gap:18px;flex-wrap:wrap;font-size:13px;color:#344f55}
#repaired:checked~.matrix i{background:#7dc9b3}#repaired:checked~.legend .fault{display:none}
#repaired:checked~.between label,#lang:checked~main header label{background:#dcf5e9;border-color:#96d7be}
label{border:1px solid #c5d4cf;cursor:pointer;display:inline-block;font-weight:600;font-size:13px;color:#145b50;white-space:nowrap;padding:7px 11px;background:white;border-radius:10px}
input{position:absolute;opacity:0;width:1px;height:1px}
#lang:focus-visible~main header label,#repaired:focus-visible~.between label{outline:3px solid #187cb2}
#lang:not(:checked)~main span[lang=zh],#lang:checked~main span[lang=en],#repaired:checked~.between .pre,#repaired:not(:checked)~.between .post{display:none}
.row{display:grid;grid-template-columns:88px minmax(0,1fr) minmax(0,1.15fr);align-items:center;gap:14px;color:#374e52;padding:15px 0;border-top:1px solid #e3eae6;font-size:14px}
.row code{font-size:13px;color:#102f31;overflow-wrap:anywhere}.row:first-of-type{margin-top:18px}
.tag{font-size:12px;font-weight:600;text-align:center;border-radius:6px;background:#fff1d7;color:#774500;padding:5px}
.tag.changed{background:#feece7;color:#a4372d}.note{margin:8px 0 0}.rule{margin-top:22px;padding-top:18px;border-top:1px solid #e3eae6}
.probe{display:inline-block;margin:10px 0 6px;padding:6px 12px;border-radius:7px;background:#e6f7ef;color:#095940;font-size:15px}
.sid{font-size:13px;word-break:break-all;display:block;padding-top:6px}
summary{cursor:pointer;color:#145b50;font-weight:650}.time{font-size:14px;border-bottom:1px solid #e3eae6;padding:8px 0}
footer{font-size:12px;color:#53676b;padding:20px 4px}footer p{margin-top:6px;font-size:12px}
@media(max-width:600px){main{padding:22px 14px}.hero,.panel{padding:20px 17px}.hero .between{display:block}
header{font-size:13px;padding-bottom:16px}.hero .date{display:block;margin-top:6px}
h2{font-size:17px}.metrics{grid-template-columns:1.25fr 1fr .9fr;gap:10px;margin-top:18px;padding-top:14px}
.metrics p{font-size:12px}.matrix{gap:3px}.matrix i{height:11px}.legend{gap:11px;font-size:12px}
.row{grid-template-columns:75px minmax(0,1fr);gap:4px 10px}.row>span:last-child{grid-column:2;font-size:13px}
.row code{font-size:12px}label{font-size:12px;padding:7px}.cap,small{font-size:11px}}
@media print{body{background:white}main{padding:0}label{display:none}.panel,.hero{break-inside:avoid}
*{print-color-adjust:exact;-webkit-print-color-adjust:exact}details{display:none}}
</style></head><body>
<input type="checkbox" id="lang" aria-label="Switch language">
<main><header><div class="brand"><div class="mark"><i></i><i></i><i></i></div>Artifact Migration &amp; Recovery Toolkit</div>
<label for="lang"><span lang="en">中文</span><span lang="zh">English</span></label></header>
<section class="hero"><div class="between"><div class="cap"><span lang="en">Recovery drill · Passed</span><span lang="zh">恢复演练 · 通过</span></div>
<small class="date">$date</small></div>
<h1><span lang="en">All $matched files verified.</span><span lang="zh">$matched 个文件全部通过校验</span></h1>
<p><span lang="en">We removed the synthetic source before migration, then damaged a JAR and deleted a POM at the destination.</span>
<span lang="zh">在迁移前移除模拟源仓库。迁移完成后，在目标仓库改坏一个 JAR 并删除一个 POM。</span></p>
<div class="metrics">
<div><b class="num">$modules</b><p><span lang="en">Maven modules</span><span lang="zh">Maven 模块</span></p></div>
<div><b class="num">$fixed</b><p><span lang="en">Files repaired</span><span lang="zh">修复文件</span></p></div>
<div><b class="num">$repeat</b><p><span lang="en">Repeat writes</span><span lang="zh">重复写入</span></p></div></div>
</section>
<section class="panel"><input id="repaired" type="checkbox">
<div class="between"><h2><span class="pre"><span lang="en">Before repair</span><span lang="zh">修复前</span></span><span class="post"><span lang="en">After repair</span><span lang="zh">修复后</span></span></h2>
<label for="repaired"><span class="pre"><span lang="en">Show after</span><span lang="zh">查看修复后</span></span><span class="post"><span lang="en">Show before</span><span lang="zh">查看修复前</span></span></label></div>
<div class="matrix" aria-hidden="true">$cells</div>
<div class="legend"><span><i class="dot"></i><span lang="en">Verified</span><span lang="zh">通过校验</span></span>
<span class="fault"><i class="dot changed"></i><span lang="en">Changed</span><span lang="zh">内容损坏</span></span>
<span class="fault"><i class="dot missing"></i><span lang="en">Missing</span><span lang="zh">文件缺失</span></span></div>
<p class="note"><span lang="en">Each cell covers up to $stride Maven module(s). SHA-256 detected the changed JAR even though its size and modification time stayed the same.</span>
<span lang="zh">每格最多代表 $stride 个模块。JAR 的大小和修改时间保持不变，SHA-256 校验仍发现内容损坏。</span></p>
</section>
<section class="panel"><h2><span lang="en">What changed</span><span lang="zh">具体修复记录</span></h2>
$rows
<p class="note"><span lang="en">The repair wrote $new_bytes bytes of replacement data. The remaining $unchanged files stayed in place.</span>
<span lang="zh">目标仓库仅写入 $new_bytes 字节的修复数据，其他 $unchanged 个文件保持原样。</span></p>
<h2 class="rule"><span lang="en">Java smoke test</span><span lang="zh">Java 调用测试</span></h2>
<code class="probe">$smoke</code><p>$smoke_note</p>
</section>
<section class="panel"><h2><span lang="en">Snapshot record</span><span lang="zh">快照记录</span></h2>
<p class="note"><span lang="en">$size bytes across $total files · $objects distinct objects · $checksums checksum files checked. The resumed migration skipped $reused files already verified.</span>
<span lang="zh">$total 个文件共 $size 字节，去重后保存 $objects 个对象。验证 $checksums 个校验文件，续传时跳过 $reused 个已核对文件。</span></p>
<div class="rule cap">SHA-256 · Manifest</div><code class="sid">$sid</code>
<details class="rule"><summary><span lang="en">Step timings</span><span lang="zh">查看各步用时</span></summary>$time_rows</details></section>
<footer>v$version · $os · Python $python<p><span lang="en">Local synthetic fixture. These timings describe one run on one machine. This drill does not measure production throughput, remote services or Maven dependency resolution.</span>
<span lang="zh">本地合成样例。耗时仅对应本机单次运行，未测试生产吞吐量、远程服务或 Maven 依赖解析。</span></p></footer>
</main></body></html>"""
