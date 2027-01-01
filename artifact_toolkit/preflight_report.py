"""Standalone, bilingual HTML for aggregate preflight results. No scripts or requests."""
from __future__ import annotations

from html import escape


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#eff4f4;color:#162f37;font:16px/1.55 system-ui,sans-serif}
main,header{max-width:940px;margin:auto;padding:20px}
header,.row,.toggle{display:flex;align-items:center;justify-content:space-between;gap:12px}
header{padding-top:28px;padding-bottom:0;font-weight:680}
.toggle{gap:0;margin-left:auto;background:#dce7e6;border-radius:9px;padding:3px}
label{cursor:pointer;padding:5px 12px;font-size:14px;border-radius:7px}
input{opacity:0;position:absolute}
#en:checked~header [for=en],#zh:checked~header [for=zh]{background:white}
input:focus-visible~header .toggle{outline:3px solid teal}
#zh:checked~[lang=en],#en:checked~[lang=zh-CN]{display:none}
article,section{padding:26px;border-radius:17px}
article{background:#103942;color:white}
h1,h2,p,ul{margin:0}
h1{font-size:clamp(26px,4vw,38px);letter-spacing:-.025em}
h2{font-size:18px;margin-bottom:14px}
article p{color:#d8ebec;margin-top:9px}
.badge{font-size:14px;font-weight:700;border-radius:18px;padding:5px 14px;color:#103942;background:#8ee2cc;white-space:nowrap}
.review{background:#ffda93}.blocked{background:#ffb4af}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-top:16px}
section{background:white;border:1px solid #dce5e7;min-width:0}
.wide{grid-column:1/-1}
section .row{font-size:15px;padding:9px 0;border-top:1px solid #eaf0f0}
b{font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.bar{display:flex;overflow:hidden;height:13px;border-radius:7px;background:#e4ebec;margin:12px 0}
.bar span{display:block;background:#138978}
.help,footer{color:#536b72;font-size:14px}
footer{padding:20px 6px}
ul{padding-left:20px}li+li{margin-top:8px}
@media(max-width:680px){.grid{grid-template-columns:1fr}article,section,main,header{padding:16px}
article .row{align-items:start;flex-direction:column-reverse}.toggle label{padding:5px 8px}}
@media print{body{background:white}header .toggle{display:none}article{color:#16383a;background:white;padding:0}article p{color:#16383a}section{break-inside:avoid}section .row{padding:4px 0}}
"""


def _page(report, zh):
    def t(en, cn):
        return cn if zh else en

    def metric(label, n):
        return f'<div class="row"><span>{label}</span><b>{n:,}</b></div>'

    source, checks, dest = report['source'], report['checksums'], report.get('target')
    status = report['status']
    label = {"ready": t("Ready", "可继续"), "review": t("Review", "需复核"),
             "blocked": t("Blocked", "已阻止")}[status]
    advice = []
    if status == 'blocked':
        advice.append(t("Resolve mismatched, orphaned or oversized checksums at the source before capture.",
                        "创建快照前，先处理源目录的校验不符、缺少对应制品或过大的校验文件。"))
    if dest and dest['changed']:
        advice.append(t("Review conflicting files locally. An applied repair preserves their original bytes in the vault.",
                        "在本地核对冲突文件。执行修复时，原文件会先保存在备份库的隔离目录中。"))
    if dest and dest['extra']:
        advice.append(t("Inspect destination-only files. Restore leaves them in place, so full verification will report drift.",
                        "核对仅存在于目标目录的文件。恢复操作不会删除它们，全量验证仍会报告差异。"))
    if not sum(checks.values()):
        advice.append(t("No SHA-256 or SHA-512 sidecars were present. Confirm the export came from a trusted source.",
                        "没有发现 SHA-256 或 SHA-512 校验文件。请确认导出目录的来源可信。"))
    if not dest:
        advice.append(t("Use --target to assess a separate destination before writing.",
                        "使用 --target 在写入前检查独立的目标目录。"))
    if status == 'ready':
        advice.append(t("Capture a snapshot, save its ID separately, and run check before restoring.",
                        "创建快照，另存快照 ID，并在恢复前执行 check。"))
    size = source['bytes']
    ratio = 100 * source['vault_payload_bytes'] / size if size else 0
    destination = ""
    if dest:
        destination = f"""
        <section class="wide"><h2>{t("Destination comparison", "目标目录对比")}</h2>
        {metric(t("Identical", "内容一致"), dest['matched'])}
        {metric(t("Missing", "需要补齐"), dest['missing'])}
        {metric(t("Different content", "内容冲突"), dest['changed'])}
        {metric(t("Only at destination", "仅目标目录存在"), dest['extra'])}
        {metric(t("Full repair writes (bytes)", "全部补齐和修复写入量（字节）"), dest['write_bytes'])}
        {metric(t("Originals to quarantine (bytes)", "隔离原文件所需容量（字节）"), dest['quarantine_bytes'])}
        </section>"""
    return f"""
    <main lang="{t('en','zh-CN')}">
    <article><div class="row"><h1>{t("Migration preflight", "迁移预检")}</h1>
    <span class="badge {status}">{label}</span></div>
    <p>{t("Read-only comparison. No snapshot created or destination files written.",
          "只读检查，未创建快照，也未写入目标文件。")}</p></article>
    <div class="grid">
    <section><h2>{t("Export and storage", "导出与存储")}</h2>
    {metric(t("Files", "文件数"), source['files'])}
    {metric(t("Distinct objects", "去重后对象数"), source['unique_objects'])}
    {metric(t("Logical bytes", "原始字节数"), size)}
    {metric(t("New vault payload (bytes)", "新备份库有效载荷（字节）"), source['vault_payload_bytes'])}
    {metric(t("Duplicate bytes", "重复字节数"), source['duplicate_bytes'])}
    <div class="bar"><span style="width:{ratio:.3f}%"></span></div>
    <p class="help">{t("Payload as a share of the export", "有效载荷占原始大小的比例")} · {ratio:.1f}%</p></section>
    <section><h2>{t("Checksum sidecars", "制品校验文件")}</h2>
    {metric(t("Valid", "通过"), checks['valid'])}
    {metric(t("Mismatch", "校验不符"), checks['mismatch'])}
    {metric(t("Missing artifact", "没有对应制品"), checks['orphan'])}
    {metric(t("Over 4 KiB", "超过 4 KiB"), checks['oversized'])}
    <p class="help">{t("Only .sha256 and .sha512 files are evaluated. Counts refer to sidecars, not individual artifacts.",
                       "仅检查 .sha256 和 .sha512 文件。按校验文件数量计数，同一制品可有多个校验文件。")}</p></section>
{destination}
    <section class="wide"><h2>{t("Next steps", "下一步")}</h2><ul>
    {''.join('<li>'+line+'</li>' for line in advice)}</ul></section></div>
    <footer>{t("Estimates exclude manifests, temporary files and filesystem overhead. Review aggregate counts and sizes before sharing.",
               "容量估算不含清单、临时文件和文件系统开销。对外分享前请确认文件数量和大小可公开。")}</footer></main>"""


def render(report: dict) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Migration preflight · 迁移预检</title><style>{STYLE}</style></head><body>
<input type="radio" name="lang" id="en" checked><input type="radio" name="lang" id="zh">
<header>Artifact Toolkit · {escape(report['version'])}<div class="toggle"><label for="en">English</label>
<label for="zh" lang="zh-CN">中文</label></div></header>{_page(report, False)}{_page(report, True)}</body></html>
"""
