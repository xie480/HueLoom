"""Persistent workbench batch preferences and scoped result decisions."""
from __future__ import annotations
import copy
import hashlib
import json
import math
import sqlite3
import uuid
from pathlib import Path

import generation_queue as queue
import studio
import workflow
import anima_cards

TERMINAL=("完成","失败","取消")
WORKFLOWS=("Anima","Krea2")


def setup(c):
    c.execute("create table if not exists workbench_hidden_batches(batch text primary key, stamp text not null)")
    c.execute("create table if not exists batch_presets(workflow text primary key, rev integer not null, enabled integer not null, refs text not null)")
    c.execute("create table if not exists batch_named_presets(id text primary key, workflow text not null, name text not null, rev integer not null, refs text not null)")
    c.execute("create table if not exists batch_preset_selection(workflow text primary key, queue_id text)")
    c.execute("create table if not exists batch_preset_runs(id text primary key, digest text not null, jobs text not null)")
    c.execute("create table if not exists batch_result_decisions(id text primary key, digest text not null, snapshot text not null, kept text not null, deleted text not null)")


def state(c):
    setup(c)
    return dict(hidden_batches=[r[0] for r in c.execute("select batch from workbench_hidden_batches")],
                batch_presets={name:active_preset(c,name) for name in WORKFLOWS},
                batch_preset_catalog={name:preset_catalog(c,name) for name in WORKFLOWS})


def fingerprint(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf8")).hexdigest()


def batch_jobs(c, batch):
    queue.snapshot_id(batch)
    rows=c.execute("select id,state from jobs where coalesce(json_extract(plan,'$.batch'),id)=? order by rowid",(batch,)).fetchall()
    if not rows or any(r["state"] not in TERMINAL for r in rows):
        raise ValueError("批次尚未全部结束，或批次不存在")
    return [dict(r) for r in rows]


def snapshot(c,batch):
    jobs=batch_jobs(c,batch)
    arts=[dict(r) for r in c.execute("""select a.id,a.job,a.path,a.hash,a.status,a.size
        from art a join jobs j on j.id=a.job where coalesce(json_extract(j.plan,'$.batch'),j.id)=?
        and a.status<>'已删除' order by a.rowid""",(batch,))]
    return dict(batch=batch,jobs=jobs,arts=arts)


def batch_preview(c,data):
    snap=snapshot(c,data.get("batch"))
    return dict(batch=snap["batch"],token=fingerprint(snap),job_ids=[j["id"] for j in snap["jobs"]],
                arts=[dict(id=a["id"],path=a["path"],size=a["size"]) for a in snap["arts"]])


def hide(c,data):
    setup(c)
    if data.get("confirmed") is not True:
        raise ValueError("请先确认清理完成批次记录")
    snap=snapshot(c,data.get("batch"))
    if data.get("token")!=fingerprint(snap):
        raise ValueError("批次结果已变化，请重新确认")
    c.execute("insert or ignore into workbench_hidden_batches values(?,?)",(snap["batch"],studio.now()))
    return dict(batch=snap["batch"],jobs=len(snap["jobs"]),arts=len(snap["arts"]))


def validate_result(c,a):
    path=Path(a["path"])
    if not path.is_file() or not path.resolve().is_relative_to(studio.WORKS.resolve()) or path.stem!=a["id"] or path.is_symlink():
        raise ValueError("非受管作品或文件不存在")
    if studio.digest(path)!=a["hash"]:
        raise ValueError("作品文件已变化")
    studio.validate_art_removal(c,a,path)
    manifest=studio.manifest_file(a["job"],path.parent)
    temp=manifest.with_suffix(".tmp")
    if temp.is_symlink() or (temp.exists() and not temp.is_file()):
        raise ValueError("作品清单临时路径不安全")
    if any(Path(row[0]).parent != path.parent for row in c.execute(
            "select path from art where job=? and status<>'已删除'",(a["job"],))):
        raise ValueError("同一任务作品目录不一致")
    if c.execute("""select 1 from records r,json_each(r.data,'$.images') i
        where r.kind='douyin_photo' and i.value=? and r.rev=(select max(rev) from records where id=r.id)
        and not coalesce(json_extract(r.data,'$.archived'),0)""",(a["id"],)).fetchone():
        raise ValueError("作品仍被抖音草稿引用")


def prune(data, *, clear=False):
    """Preflight exact targets; optionally hide the batch only after every result is removed."""
    if data.get("confirmed") is not True:
        raise ValueError("请先确认成果筛选")
    operation=queue.snapshot_id(data.get("request_id"))
    if clear and data.get("keep") not in (None,[]):
        raise ValueError("一键清理不接受保留作品列表")
    keep=[] if clear else data.get("keep")
    if not isinstance(keep,list) or (not clear and not keep) or not all(isinstance(x,str) for x in keep) or len(set(keep))!=len(keep):
        raise ValueError("请至少勾选一张要保留的作品")
    digest=fingerprint(dict(mode='clear',data=data)) if clear else fingerprint(data)
    with studio.db() as c:
        setup(c)
        existing=c.execute("select * from batch_result_decisions where id=?",(operation,)).fetchone()
        if existing:
            if existing["digest"]!=digest:
                raise ValueError("同一筛选请求内容已变化")
            original=json.loads(existing["snapshot"])
        else:
            original=snapshot(c,data.get("batch"))
            if data.get("token")!=fingerprint(original):
                raise ValueError("批次成果已变化，请重新勾选确认")
            if not set(keep)<=set(a["id"] for a in original["arts"]):
                raise ValueError("选择中包含其他批次或已不存在的作品")
            try:
                for a in original["arts"]:
                    if a["id"] not in keep: validate_result(c,a)
            except (ValueError,OSError) as exc:
                if not clear: raise
                return dict(kept=[],deleted=[],remaining=[a["id"] for a in original["arts"]],
                            error=str(exc),cleared=False)
            c.execute("insert into batch_result_decisions values(?,?,?,?,?)",
                      (operation,digest,studio.encode(original),studio.encode(keep),"[]"))
    targets=[a for a in original["arts"] if a["id"] not in keep]
    error=None
    for target in targets:
        try:
            with studio.db() as c:
                row=c.execute("select deleted from batch_result_decisions where id=?",(operation,)).fetchone()
                deleted=json.loads(row[0])
                if target["id"] in deleted: continue
                expected=dict(original,arts=[a for a in original["arts"] if a["id"] not in deleted])
                if snapshot(c,original["batch"])!=expected:
                    raise ValueError("批次成果已变化，剩余文件未删除")
                validate_result(c,target)
                studio.decide(c,target["id"],"删除")
                c.execute("update batch_result_decisions set deleted=? where id=?",
                          (studio.encode(deleted+[target["id"]]),operation))
        except (ValueError,OSError,sqlite3.Error) as exc:
            error=str(exc)
            if not Path(target["path"]).exists():
                error+="；该文件已不在原路径，删除记录未确认，需核对"
            break
    with studio.db() as c:
        deleted=json.loads(c.execute("select deleted from batch_result_decisions where id=?",(operation,)).fetchone()[0])
        remaining=[a["id"] for a in targets if a["id"] not in deleted]
        cleared=False
        if clear:
            # Race-safe final check: the batch cannot disappear while it still contains artwork.
            try:
                current=snapshot(c,original["batch"])
                remaining=[a["id"] for a in current["arts"]]
                if not error and not remaining and current["jobs"]==original["jobs"]:
                    c.execute("insert or ignore into workbench_hidden_batches values(?,?)",(original["batch"],studio.now()))
                    cleared=True
                elif not error:
                    error="批次在清理期间发生变化，未隐藏记录"
            except (ValueError,OSError) as exc:
                error=error or str(exc)
    result=dict(kept=keep,deleted=deleted,remaining=remaining,error=error)
    if clear: result["cleared"]=cleared
    return result


def preset(c,name):
    if name not in WORKFLOWS: raise ValueError("未知工作流")
    row=c.execute("select * from batch_presets where workflow=?",(name,)).fetchone()
    return dict(rev=row["rev"],enabled=bool(row["enabled"]),refs=json.loads(row["refs"])) if row else dict(rev=0,enabled=False,refs=[])


def preset_catalog(c, name):
    if name not in WORKFLOWS:
        raise ValueError("未知工作流")
    old=preset(c,name)
    selection=c.execute("select queue_id from batch_preset_selection where workflow=?",(name,)).fetchone()
    active=selection[0] if selection is not None else ("legacy" if old["enabled"] else None)
    items=[]
    if old["rev"]:
        items.append(dict(id="legacy",name="原有预定队列",rev=old["rev"],refs=old["refs"]))
    items.extend(dict(id=row["id"],name=row["name"],rev=row["rev"],refs=json.loads(row["refs"]))
                 for row in c.execute("select * from batch_named_presets where workflow=? order by rowid",(name,)))
    if active and not any(x["id"]==active and x["refs"] for x in items):
        active=None
    return dict(items=items,active=active)


def active_preset(c,name):
    catalog=preset_catalog(c,name)
    current=next((x for x in catalog["items"] if x["id"]==catalog["active"]),None)
    if current is None:
        old=preset(c,name)
        return dict(old,enabled=False) if not catalog["items"] or all(x["id"]=="legacy" for x in catalog["items"]) else dict(rev=0,enabled=False,refs=[])
    if current["id"]=="legacy":
        return dict(preset(c,name),enabled=True)
    return dict(current,enabled=True)


def manage_preset(c,data):
    setup(c)
    name=data.get("workflow")
    catalog=preset_catalog(c,name)
    op=data.get("action")
    key=data.get("id")
    current=next((x for x in catalog["items"] if x["id"]==key),None)
    if op=="select" and key is None:
        c.execute("insert into batch_preset_selection values(?,null) on conflict(workflow) do update set queue_id=null",(name,))
        return preset_catalog(c,name)
    if key is not None and (not current or data.get("expected_rev")!=current["rev"]):
        raise ValueError("预定队列已变化，请刷新")
    if op=="save":
        title=data.get("name")
        refs=data.get("refs")
        enable=data.get("activate",False)
        if not isinstance(title,str) or not 1<=len(title.strip())<=80 or not isinstance(refs,list) or len(refs)>queue.MAX_QUEUE_JOBS or type(enable) is not bool or (enable and not refs):
            raise ValueError("队列名称或条目无效")
        title=title.strip()
        if any(x["name"].casefold()==title.casefold() and x["id"]!=key for x in catalog["items"]):
            raise ValueError("已有同名预定队列")
        choices=workflow.catalog(name)["presets"] if name=="Anima" and any(isinstance(ref,dict) for ref in refs) else None
        for ref in refs:
            validate_preset_entry(c,ref,name,choices)
        newkey=uuid.uuid4().hex if key in (None,"legacy") else key
        rev=1 if key in (None,"legacy") else current["rev"]+1
        if key=="legacy":
            # Explicit save transfers the legacy configuration to named ownership.
            c.execute("delete from batch_presets where workflow=?",(name,))
        c.execute("insert into batch_named_presets values(?,?,?,?,?) on conflict(id) do update set name=excluded.name,rev=excluded.rev,refs=excluded.refs",
                  (newkey,name,title,rev,studio.encode(refs)))
        if enable or (catalog["active"]==key and key is not None):
            selected=newkey if refs else None
            c.execute("insert into batch_preset_selection values(?,?) on conflict(workflow) do update set queue_id=excluded.queue_id",(name,selected))
        result=preset_catalog(c,name)
        return dict(next(x for x in result["items"] if x["id"]==newkey),active=result["active"])
    if not current:
        raise ValueError("请选择预定队列")
    if op=="select":
        if not current["refs"]:raise ValueError("空队列不能启用")
        c.execute("insert into batch_preset_selection values(?,?) on conflict(workflow) do update set queue_id=excluded.queue_id",(name,key))
    elif op=="delete":
        if data.get("confirmed") is not True:raise ValueError("请确认删除预定队列")
        if key=="legacy":
            c.execute("delete from batch_presets where workflow=?",(name,))
        else:
            c.execute("delete from batch_named_presets where id=? and workflow=?",(key,name))
        if catalog["active"]==key:
            c.execute("insert into batch_preset_selection values(?,null) on conflict(workflow) do update set queue_id=null",(name,))
    else:
        raise ValueError("未知操作")
    return preset_catalog(c,name)


def combo(c,ref,name):
    if (not isinstance(ref,list) or len(ref)!=2 or not isinstance(ref[0],str)
            or type(ref[1]) is not int or ref[1]<1):
        raise ValueError("无效组合版本")
    item=studio.record(c,*ref)
    latest=c.execute("select data from records where id=? order by rev desc limit 1",(ref[0],)).fetchone()
    current=json.loads(latest[0])
    if item["kind"] not in ("full","lora") or item["data"].get("archived") or current.get("archived") or current.get("deleted"):
        raise ValueError("预定组合已归档或删除")
    d=item["data"]
    if (d["config"]["name"] if item["kind"]=="full" else d.get("workflow","Anima"))!=name:
        raise ValueError("预定组合与当前工作流不兼容")
    return item


def save_preset(c,data):
    setup(c)
    name=data.get("workflow")
    current=preset(c,name)
    refs=data.get("refs")
    enabled=data.get("enabled")
    if data.get("expected_rev")!=current["rev"] or not isinstance(refs,list) or len(refs)>queue.MAX_QUEUE_JOBS or type(enabled) is not bool or (enabled and not refs):
        raise ValueError("预定批次已变化，或组合列表无效")
    choices=workflow.catalog(name)["presets"] if name=="Anima" and any(isinstance(ref,dict) for ref in refs) else None
    for ref in refs: validate_preset_entry(c,ref,name,choices)
    rev=current["rev"]+1
    c.execute("""insert into batch_presets values(?,?,?,?)
        on conflict(workflow) do update set rev=excluded.rev,enabled=excluded.enabled,refs=excluded.refs""",
              (name,rev,int(enabled),studio.encode(refs)))
    return preset(c,name)


def model_preset(name, model, choices=None):
    """验证 Anima 模型预设；Krea2 保持当前工作流模型。"""
    if name == "Krea2":
        if model is not None:
            raise ValueError("Krea2 预定使用当前工作台模型")
        return None
    choices = workflow.catalog(name)["presets"] if choices is None else choices
    if model is None:
        model = next((p["model"] for p in choices if "turbo" in p["model"].lower() and not p["disable_turbo_lora"]), None)
    preset = next((p for p in choices if p["model"] == model), None)
    if preset is None:
        raise ValueError("预定模型不在当前 Checkpoint 预设中")
    return preset


def validate_preset_entry(c, entry, name, choices=None):
    """校验新类型和旧组合引用；旧记录保留原使用当前模型的行为。"""
    if isinstance(entry, list):
        combo(c, entry, name)
        return
    if not isinstance(entry, dict):
        raise ValueError("预定条目无效")
    kind = entry.get("kind")
    fields = {"combo": {"kind", "ref", "model"}, "lora": {"kind", "id", "file", "strength", "trigger", "model", "label"},
              "checkpoint": {"kind", "model"}}
    if kind not in fields or set(entry) != fields[kind]:
        raise ValueError("预定条目类型或字段无效")
    preset = model_preset(name, entry["model"], choices)
    if kind == "combo":
        combo(c, entry["ref"], name)
    elif kind == "checkpoint":
        if not preset or not entry["model"]:
            raise ValueError("请选择当前工作流的独立 Checkpoint 预设")
    else:
        if (not isinstance(entry["id"], str) or not entry["id"] or
                not isinstance(entry["file"], str) or not entry["file"] or len(entry["file"])>500 or
                type(entry["strength"]) not in (int,float) or not math.isfinite(entry["strength"]) or
                not isinstance(entry["trigger"], str) or len(entry["trigger"])>8000 or
                not isinstance(entry["label"],str) or not entry["label"].strip() or len(entry["label"])>500):
            raise ValueError("单 LoRA 参数无效")
        if preset and preset["disable_turbo_lora"] and workflow.is_turbo_lora(entry["file"]):
            raise ValueError("所选 Checkpoint 不加载 Turbo 专用 LoRA，请切换 Turbo 模型")


def config_for_entry(c, base, entry, choices=None):
    """每项从同一独立基线开始，仅应用本项模型和 LoRA，不向下一项泄漏。"""
    name = base["name"]
    validate_preset_entry(c, entry, name, choices)
    if isinstance(entry, list):
        item = combo(c, entry, name)
        return config_for_combo(base,item), {"id":item["id"],"rev":item["rev"],"name":item["data"]["name"]}
    kind = entry["kind"]
    if kind == "combo":
        item = combo(c, entry["ref"], name)
        cfg = config_for_combo(base,item)
        info = {"id":item["id"],"rev":item["rev"],"name":item["data"]["name"],"kind":kind}
    else:
        cfg = copy.deepcopy(base)
        layoutkey = "anima_layout" if name == "Anima" else "krea_layout"
        catalog = workflow.catalog(name, cfg.get(layoutkey,anima_cards.empty_layout()))
        if cfg["version"] != catalog["version"]:
            raise ValueError("工作台版本已变化")
        cfg["values"] = workflow.compatible_values(cfg,catalog)
        values = cfg["values"]
        flag, filekey = ("enabled","lora_name") if name == "Anima" else ("on","lora")
        for card in catalog["cards"]:
            key = card["id"] + "/"
            values[key+flag] = False
            values[key+"trigger_words"] = ""
        cfg[layoutkey] = copy.deepcopy(catalog[layoutkey])
        if kind == "lora":
            card = next((card for card in catalog["cards"] if card["id"] == entry["id"]), None)
            if card is None:
                raise ValueError("单 LoRA 卡片不存在或已移除，请重新选择")
            key = card["id"] + "/"
            values.update({key+flag:True, key+filekey:entry["file"], key+"strength":entry["strength"],
                           key+"trigger_words":entry["trigger"]})
            info = {"kind":kind,"name":entry["label"],"file":entry["file"]}
        else:
            info = {"kind":kind,"name":entry["model"]}
    preset = model_preset(name,entry["model"],choices)
    if preset:
        values = cfg["values"]
        # 同模型保留用户当前调参；切换模型才应用插件配套采样与提示词参数。
        if values[workflow.PROFILE["model"]] != preset["model"]:
            workflow.apply_profile(values, preset)
        info["model"] = preset["model"]
        if preset["disable_turbo_lora"] and kind == "combo":
            catalog = workflow.catalog(name,cfg["anima_layout"])
            for card in catalog["cards"]:
                key = card["id"] + "/"
                if (values[key+"enabled"] and (not card["refine"] or values["2140/value"] and values["2131/use_refine"])
                        and workflow.is_turbo_lora(values[key+"lora_name"])):
                    raise ValueError(f"组合 {info['name']} 含 Turbo 专用 LoRA，请选择 Turbo 模型")
    return cfg, info


def config_for_combo(base,item):
    """Use one deep-copied generation baseline; replace only the saved LoRA configuration."""
    cfg=copy.deepcopy(base)
    name=cfg["name"]; d=item["data"]
    layoutkey="anima_layout" if name=="Anima" else "krea_layout"
    versionkey="anima_version" if name=="Anima" else "krea_version"
    flag="enabled" if name=="Anima" else "on"
    filekey="lora_name" if name=="Anima" else "lora"
    fields=(flag,filekey,"strength","trigger_words")
    spec=workflow.catalog(name,cfg.get(layoutkey,anima_cards.empty_layout()))
    if cfg["version"]!=spec["version"]: raise ValueError("工作台版本已变化")
    if item["kind"]=="full":
        saved=d["config"]
        target=workflow.catalog(name,saved.get(layoutkey,anima_cards.empty_layout()))
        if saved["version"]!=target["version"]: raise ValueError("完整组合工作流版本已变化")
        saved_values=workflow.compatible_values(saved,target)
        members=None
    else:
        members=d["cards"]
        ids={card["id"] for card in spec["cards"]}
        if d.get(versionkey) and d[versionkey]!=spec["version"]:
            raise ValueError("LoRA 组合工作流版本已变化")
        target=spec
        if any(x.get("id") and x["id"] not in ids for x in members) or layoutkey in d:
            target=workflow.catalog(name,d.get(layoutkey,cfg.get(layoutkey,anima_cards.empty_layout())))
        saved_values=None
    base_values=workflow.compatible_values(cfg,spec)
    lora_keys={card["id"]+"/"+field for card in target["cards"] for field in fields}
    next_values={k:(v if k in lora_keys else base_values.get(k,v)) for k,v in target["values"].items()}
    if saved_values is not None:
        for key in lora_keys: next_values[key]=saved_values[key]
    else:
        for card in target["cards"]: next_values[card["id"]+"/"+flag]=False
        assigned=set()
        for m in members:
            card=next((x for x in target["cards"] if x["id"] not in assigned and
                       (x["id"]==m["id"] if m.get("id") else next_values[x["id"]+"/"+filekey]==m["file"])),None)
            if not card: raise ValueError("组合包含当前无法恢复的 LoRA 卡片")
            key=card["id"]+"/"; assigned.add(card["id"])
            next_values.update({key+flag:bool(m.get("enabled",True)),key+filekey:m["file"],
                                key+"strength":m["strength"],key+"trigger_words":m.get("trigger","")})
    cfg["values"]=next_values
    cfg[layoutkey]=copy.deepcopy(target[layoutkey])
    return cfg


def generate_preset(c,data,freeze,inventory,*,trial=False):
    setup(c)
    if data.get("confirmed") is not True: raise ValueError("请确认按预定批次生成")
    request=queue.snapshot_id(data.get("request_id"))
    token=fingerprint({"trial": True, "request": data} if trial else data)
    old=c.execute("select digest,jobs from batch_preset_runs where id=?",(request,)).fetchone()
    if old:
        if old["digest"]!=token: raise ValueError("同一生成请求内容已变化")
        return json.loads(old["jobs"])
    payload=copy.deepcopy(data["payload"])
    base=payload["config"]
    base.pop("seed_modes_resolved",None)
    name=base["name"]
    current=active_preset(c,name)
    catalog=preset_catalog(c,name)
    if not current["enabled"] or current["rev"]!=data.get("rev") or (catalog["active"]!="legacy" and data.get("queue_id")!=catalog["active"]) or ("queue_id" in data and data["queue_id"]!=catalog["active"]):
        raise ValueError("预定批次已变化，请刷新后生成")
    if queue.drafts(c): raise ValueError("已有待生成快照，请先处理或关闭预定批次")
    refs=current["refs"]
    if not refs:
        raise ValueError("预定批次为空")
    if trial:
        # A trial always uses the current primary prompts, not storyboard
        # overrides or the requested number of batch candidates.
        refs=refs[:1]
        payload.update(count=1,scenes=[])
    total=payload.get("count",1)*max(1,len(payload.get("scenes") or []))*len(refs)
    if total>queue.MAX_QUEUE_JOBS: raise ValueError("预定批次最多100项任务")
    choices=workflow.catalog(name)["presets"] if name=="Anima" and any(isinstance(ref,dict) for ref in refs) else None
    available=None
    for i,ref in enumerate(refs):
        group=copy.deepcopy(payload)
        group["config"], info = config_for_entry(c,base,ref,choices)
        spec=workflow.catalog(name,group["config"]["anima_layout" if name=="Anima" else "krea_layout"])
        values=group["config"]["values"]
        on="/enabled" if name=="Anima" else "/on"
        filename="/lora_name" if name=="Anima" else "/lora"
        active_files=[values[card["id"]+filename] for card in spec["cards"] if values[card["id"]+on]]
        if active_files and available is None:
            available=inventory()
            if not isinstance(available,list) or not all(isinstance(x,str) for x in available):
                raise ValueError('无法核对 ComfyUI LoRA 文件清单')
            available=set(available)
        for file in active_files:
            if file not in available:
                raise ValueError(f"预定条目 {info['name']} 的 LoRA 文件不存在或已改名：{file}")
        group["request_id"]=uuid.uuid5(uuid.NAMESPACE_OID,request+":"+str(i)).hex
        def freeze_named(payload,key,info=info):
            plans=freeze(payload,key)
            for plan in plans:
                plan["plan"]["preset_combo"]=copy.deepcopy(info)
            return plans
        if trial:
            # Directly append one independent frozen job to the FIFO. Do not
            # stage, launch, consume or mutate any pending snapshot.
            entries=freeze_named(group,request)
            if len(entries)!=1:
                raise ValueError("试生成只能提交一项请求")
            queue.freeze_lora_names(c,entries)
            entry=entries[0]
            plan=dict(entry["plan"],preset_trial=True,batch=request)
            stamp=studio.now()
            c.execute("INSERT INTO jobs VALUES(?,'排队',?,?,null,'',?)",
                      (entry["id"],studio.encode(plan),stamp,stamp))
            result=[dict(id=entry["id"])]
            c.execute("insert into batch_preset_runs values(?,?,?)",(request,token,studio.encode(result)))
            return result
        queue.stage(c,group,freeze_named)
    snapshots=queue.listing(c)
    result=queue.launch(c,dict(ids=[x["id"] for x in snapshots],tokens=[x["token"] for x in snapshots],confirmed=True))
    c.execute("insert into batch_preset_runs values(?,?,?)",(request,token,studio.encode(result)))
    return result
