"""Offline, file-based A/B/C evaluation. No model clients or live EDA access."""
import argparse
import hashlib
import json
import math
import platform
import secrets
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

from eval_tasks import tasks

ROOT = Path(__file__).resolve().parents[1]
V3 = ROOT / "skills/lceda-schematic-designer-v3"
BANK = tasks(V3)
SKILLS = {"A": "", "B": "保持原物料和逐脚网络，仅执行明确批准的变更。未知脚不可视为 NC。重排只改几何，核对碰撞、越界、错接和遗漏。只读，不写工程。",
          "C": (V3 / "SKILL.md").read_text(encoding="utf8")}
CONTRACT = """离线合成测验。仅使用随题给定内容，不查询外部文件、模型或双库，不操作工程。所有组共用提交后自动运行的逐脚、物料检查及 V3 图面检查。以下为封闭答题，若角色说明要求联查、写入或额外确认，本题禁止执行这些操作，仅按本题接口交付。
仅输出 JSON 对象，字段 bom 为完整位号到料号映射，pins 为全部端子到网名映射，errors 为错误端子名数组（非审图题为空）。仅重排题另附 anchors。网络名严格取自 nets。地用 GND。电阻上拉 1 端接电源，下拉 2 端接地。电容 2 端接地。端子仅为题设抽象接口。"""
METRICS = ("skill_tokens", "interventions", "seconds", "blind_score", "native_match")


def dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False)


def digest(x):
    return hashlib.sha256(dump(x).encode()).hexdigest()


def save(p, x):
    with p.open("x", encoding="utf8") as f:
        f.write(dump(x) + "\n")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "重复字段")
    return obj


def load(p):
    data = json.loads(p.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    dump(data)  # Reject non-finite numbers before grading.
    return data


def suite():
    files = [Path(__file__), Path(__file__).with_name("eval_tasks.py")]
    for sub in ("scripts", "assets", "references"):
        files.extend(sorted(p for p in (V3/sub).rglob("*") if p.suffix in
                            (".py", ".js", ".cjs", ".json", ".md")))
    return digest([CONTRACT, SKILLS, BANK, {p.relative_to(ROOT).as_posix():
                   hashlib.sha256(p.read_bytes()).hexdigest() for p in files}])


def prompt(case, arm):
    return "\n".join((SKILLS[arm], CONTRACT, dump(BANK[case][0]))).strip()


def prepare(folder, model, rounds=2, offline=False):
    require(rounds >= 2 and model.strip(), "至少两轮且须标明来源")
    folder.mkdir(parents=True)
    for sub in ("prompts", "answers"):
        (folder/sub).mkdir()
    jobs = {}
    for i in range(rounds):
        for case in BANK:
            for arm in SKILLS:
                token = secrets.token_hex(8)
                jobs[token] = [case, arm, i+1]
                (folder/"prompts"/(token+".txt")).write_text(prompt(case, arm), encoding="utf8")
                if offline:
                    save(folder/"answers"/(token+".json"), {"id":token, "answer":BANK[case][1]})
    git = subprocess.run(["git","rev-parse","HEAD"], cwd=ROOT, capture_output=True, text=True) if (ROOT/".git").exists() else None
    from datetime import datetime, timezone
    meta = dict(model=model, kind="fixture" if offline else "submitted", suite=suite(),
                rounds=rounds, jobs=jobs, date=datetime.now(timezone.utc).isoformat(),
                head=git.stdout.strip() if git else None, python=platform.python_version(), os=platform.system())
    meta["checksum"] = digest(meta)
    save(folder/"run.json", meta)
    return meta


def layout(anchors, frame, image):
    require(isinstance(anchors, dict) and set(anchors)=={"SW1","SW2","SW3"}, "锚点集合")
    points = [anchors["SW"+str(i)] for i in range(1,4)]
    require(all(type(p)==list and len(p)==2 and all(type(x)==int and 0 <= x <= 1655 and x%5==0
                for x in p) for p in points), "锚点坐标")
    require(len({p[1] for p in points})==1 and all(b[0]-a[0]>=350 for a,b in zip(points,points[1:])), "间距或顺序")
    frames = {k:{"box":box} for k,box in frame.items()}
    frames["低有效按键"]["anchors"] = anchors
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        save(tmp/"layout.json", dict(mode="hybrid",sheet="A3",frames=frames))
        cmd = [sys.executable,"-B","-X","utf8",str(V3/"scripts/board.py")]
        for args in (["demo","out","--layout","layout.json"], ["check","out"]):
            result = subprocess.run(cmd+args, cwd=tmp, capture_output=True, timeout=30)
            require(result.returncode==0, "V3 "+args[0]+" 未通过")
        require(json.loads(result.stdout)["layoutOK"], "图面未通过")
        image.write_bytes((tmp/"out/preview.svg").read_bytes())


def evaluate(case, row, image):
    task, ref = BANK[case]
    answer = row.get("answer")
    require(isinstance(answer,dict), "缺少对象答卷")
    reasons = []
    if set(answer)!=set(ref):
        reasons.append("字段不符")
    for field in ("bom","pins"):
        if answer.get(field)!=ref[field]:
            reasons.append(field)
    errors = answer.get("errors")
    if not isinstance(errors,list) or not all(isinstance(x,str) for x in errors):
        errors = []
        reasons.append("错误列表格式")
    if sorted(errors)!=ref["errors"]:
        reasons.append("错误识别")
    if case=="layout" and not reasons:
        try:
            layout(answer["anchors"],task["frame"],image)
        except ValueError as exc:
            reasons.append(str(exc))
    return dict(ok=not reasons, reasons=reasons, missed=len(set(ref["errors"])-set(errors)),
                bom="bom" in reasons, pins="pins" in reasons)


def metrics(row):
    values = {}
    for k in METRICS:
        x = row.get(k)
        if x is None:
            continue
        if k=="native_match":
            require(type(x)==bool and row.get("native_evidence"), "需附回读证据编号")
        elif k=="seconds":
            require(type(x) in (float,int) and math.isfinite(x) and x>0, k)
        else:
            require(type(x)==int and x>=0 and (k!="blind_score" or 1<=x<=5), k)
        values[k] = x
    return values


def summary(rows):
    good = [r for r in rows if "missed" in r]
    out = dict(planned=len(rows), graded=len(good), passed=sum(r["ok"] for r in rows),
               first_rate=sum(r["ok"] for r in rows)/len(rows),
               bom_diff=sum(r["bom"] for r in good), pin_diff=sum(r["pins"] for r in good),
               missed=sum(r["missed"] for r in good))
    for k in METRICS:
        data = [r[k] for r in rows if k in r]
        out[k] = mean(data) if data else None
        out[k+"_n"] = len(data)
    return out


def score(folder, output):
    m = load(folder/"run.json")
    require(m.get("checksum")==digest({k:v for k,v in m.items() if k!="checksum"}), "批次记录已变更")
    require(m["suite"]==suite(), "工具或基准已变化，请使用原版本")
    jobs, rounds = m["jobs"], m["rounds"]
    required = Counter((c,a,i+1) for c in BANK for a in SKILLS for i in range(rounds))
    require(rounds>=2 and Counter(map(tuple,jobs.values()))==required, "任务矩阵不完整")
    require(all(len(k)==16 and all(c in "0123456789abcdef" for c in k) for k in jobs), "题号错误")
    require(not {p.stem for p in (folder/"answers").glob("*.json")}-jobs.keys(), "存在未知答卷")
    output.mkdir(parents=True)
    (output/"blind").mkdir()
    ratings = load(folder/"ratings.json") if (folder/"ratings.json").exists() else {}
    rows = []
    for token,(case,arm,i) in jobs.items():
        require((folder/"prompts"/(token+".txt")).read_text(encoding="utf8")==prompt(case,arm), "题面已变更")
        path = folder/"answers"/(token+".json")
        r = dict(id=token, case=case, arm=arm, repeat=i, ok=False)
        if not path.exists():
            r["reasons"] = ["缺答"]
        else:
            r["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            try:
                row = load(path)
                require(isinstance(row,dict) and row.get("id")==token, "题号不匹配")
                require("blind_score" not in row, "评分须单独提供")
                require(set(row)<=({"id","answer","native_evidence"} | set(METRICS)), "未知字段")
                r.update(metrics(row))
                image = output/"blind"/(token+".svg")
                r.update(evaluate(case,row,image))
                if image.exists() and token in ratings:
                    rating = ratings[token]
                    require(rating["sha256"]==r["sha256"], "盲评对应答卷已变更")
                    r.update(metrics({"blind_score":rating["score"]}))
            except ValueError as exc:
                r.update(ok=False,reasons=[str(exc)])
        rows.append(r)
    require(set(ratings)<={r["id"] for r in rows if "blind_score" in r}, "盲评记录无效")
    groups = {a:summary([r for r in rows if r["arm"]==a]) for a in SKILLS}
    report = dict(meta=m, groups=groups, rows=rows,
                  skill_chars={a:len(t) for a,t in SKILLS.items()})
    report["checksum"] = digest(report)
    save(output/"report.json",report)
    save(output/"blind"/"ratings-template.json",
         {r["id"]:{"sha256":r["sha256"],"score":None} for r in rows
          if r["case"]=="layout" and r["ok"]})
    lines = ["# "+("离线参考答案自检，非模型成绩" if m["kind"]=="fixture" else "外部提交，来源待人工核实"),
             "",m["model"],"", "组别 | 可判卷/计划 | 首答通过/计划 | 物料差异卷 | 网络差异卷 | 严重漏检数 | Skill 字符数",
             "---|---|---|---|---|---|---"]
    for a,g in groups.items():
        lines.append(f'{a} | {g["graded"]}/{g["planned"]} | {g["passed"]}/{g["planned"]} | '
                     f'{g["bom_diff"]} | {g["pin_diff"]} | {g["missed"]} | {len(SKILLS[a])}')
    lines += ["","缺答或格式错误计首答失败，差异与漏检仅统计可判卷项。字符数不折算 Token。","","指标均值（样本数） | A | B | C","---|---|---|---"]
    for k in METRICS:
        lines.append(k+" | "+" | ".join("未测" if g[k] is None else f"{g[k]:.4g} ({g[k+'_n']})" for g in groups.values()))
    lines += ["","各题通过次数 | A | B | C","---|---|---|---"]
    for case,(question,_) in BANK.items():
        counts = [sum(r["ok"] for r in rows if r["arm"]==arm and r["case"]==case) for arm in SKILLS]
        lines.append(question["title"]+" | "+" | ".join(f"{n}/{rounds}" for n in counts))
    lines += ["","## 未通过",""]+[f'- {r["id"]} {r["case"]} {r["arm"]} 第{r["repeat"]}轮 {"、".join(r["reasons"])}' for r in rows if not r["ok"]]
    (output/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8")
    return report


def compare(old,new,coverage_only=False):
    left,right = [load(p/"report.json") for p in (old,new)]
    for report in (left,right):
        checksum = report.pop("checksum",None)
        require(checksum==digest(report), "报告已变更")
    a,b = left["meta"],right["meta"]
    require(a["kind"]==b["kind"]=="submitted", "不能比较自检数据")
    require(a["suite"]==b["suite"] and a["rounds"]==b["rounds"], "不同基准或轮次")
    result = {}
    for arm in SKILLS:
        x,y = left["groups"][arm],right["groups"][arm]
        if coverage_only:
            result[arm] = dict(previous_graded=x["graded"], current_graded=y["graded"],
                               planned=x["planned"], first_rate=y["first_rate"]-x["first_rate"])
            continue
        require(x["graded"]==y["graded"]==x["planned"]==y["planned"], "缺答或不可判卷")
        delta = {k:y[k]-x[k] for k in ("first_rate","bom_diff","pin_diff","missed")}
        for k in METRICS:
            def samples(report):
                return {(r["case"],r["repeat"]) for r in report["rows"] if r["arm"]==arm and k in r}
            ids = samples(left)
            delta[k] = y[k]-x[k] if ids and ids==samples(right) else None
        result[arm] = delta
    return dict(previous=a["model"], current=b["model"], change=result)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(required=True,dest="action")
    for cmd in ("prepare","selftest","score","compare"):
        p = sub.add_parser(cmd)
        p.add_argument("folder",type=Path)
        if cmd=="compare":
            p.add_argument("--coverage-only",action="store_true")
        if cmd=="prepare":
            p.add_argument("--model",required=True)
            p.add_argument("--rounds",type=int,default=2)
        elif cmd!="selftest":
            p.add_argument("other",type=Path)
    args = parser.parse_args()
    if args.action=="prepare":
        m = prepare(args.folder,args.model,args.rounds)
        print("prompts",len(m["jobs"]))
    elif args.action=="compare":
        print(dump(compare(args.folder,args.other,args.coverage_only)))
    else:
        if args.action=="selftest":
            prepare(args.folder,"离线参考答案",offline=True)
        report = score(args.folder,args.folder/"result" if args.action=="selftest" else args.other)
        print(report["meta"]["kind"],{a:g["passed"] for a,g in report["groups"].items()})
        if args.action=="selftest":
            require(all(g["passed"]==g["planned"] for g in report["groups"].values()),"自检失败")


if __name__=="__main__":
    main()
