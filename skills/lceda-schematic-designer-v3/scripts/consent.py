"""Interactive human checkpoints. A manifest identifies a version, never a decision."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import secrets
import time

import intake
from intake import need, digest

MODES = {'core':'模式二 · 用户选核心器件，AI 配外围', 'all':'模式一 · 用户逐项选择',
         'recommend':'模式三 · AI 推荐整套，用户审核'}
LABELS = {'legacy':'保留旧网名例外','selection':'确认选型', 'change':'确认变更', 'circuit':'确认逐脚电路',
          'write':'批准一次原生写入', 'experiment':'批准一次固定框实验写入'}


def log_dir():
    return Path.home()/'.eda-pilot'/'approval-log'


def human(stage, detail):
    """No stdin, environment answer, CLI yes, automated clicking or reusable code."""
    try:
        import tkinter as tk
        from tkinter import ttk
        from tkinter.scrolledtext import ScrolledText
        win = tk.Tk()
    except Exception as exc:
        raise RuntimeError('本机确认窗口不可用，停止审批。请在有桌面和 Tk 的环境运行') from exc
    agreed = []
    token = str(secrets.randbelow(900000)+100000)
    start = time.monotonic()
    try:
        win.title('EDA-Pilot V3.1  |  '+LABELS[stage])
        win.geometry('820x620')
        ttk.Label(win,text=LABELS[stage]+'   ·   请本人核对本次操作，拒绝或关闭会停止。',padding=10).pack()
        box = ScrolledText(win,wrap='word',font=('Microsoft YaHei UI',10))
        box.insert('1.0',detail)
        box.configure(state='disabled')
        box.pack(fill='both',expand=True,padx=10)
        check = tk.BooleanVar(master=win,value=False)
        ttk.Checkbutton(win,text='我已核对上述版本、选择和影响，同意本次操作',variable=check).pack(pady=6)
        line = ttk.Frame(win)
        line.pack(pady=10)
        ttk.Label(line,text='仅在此窗口输入  '+token+'  ').pack(side='left')
        entry = ttk.Entry(line,width=10)
        entry.pack(side='left')
        def allow():
            if check.get() and entry.get()==token and time.monotonic()-start<600:
                agreed.append(True)
                win.quit()
            else:
                win.bell()
        ttk.Button(line,text='拒绝并停止',command=win.quit).pack(side='left',padx=10)
        ttk.Button(line,text=LABELS[stage],command=allow).pack(side='left')
        win.protocol('WM_DELETE_WINDOW',win.quit)
        win.bind('<Escape>',lambda event:win.quit())
        win.after(600000,win.quit)
        win.mainloop()
    finally:
        win.destroy()
    return bool(agreed)


def confirm(stage, payload, description):
    scope=digest(payload)
    text=description+'\n\n本次版本  '+scope
    need(human(stage,text),'未获本人确认，操作停止')
    record=dict(stage=stage,scope=scope,at=datetime.now(timezone.utc).isoformat(),
                id=secrets.token_hex(16),detail=text)
    folder=log_dir()
    folder.mkdir(parents=True,exist_ok=True)
    with (folder/(record['id']+'.json')).open('x',encoding='utf8') as fp:
        json.dump(record,fp,ensure_ascii=False,indent=2)
    return dict(id=record['id'],stage=stage,scope=scope,record=digest(record))


def verify_record(ref, stage, payload):
    need(isinstance(ref,dict) and re.fullmatch('[0-9a-f]{32}',ref.get('id','')),'缺少本机确认记录')
    record=intake.read(log_dir()/(ref['id']+'.json'))
    need(record['id']==ref['id'] and record['stage']==ref['stage']==stage
         and record['scope']==ref['scope']==digest(payload) and digest(record)==ref['record'],
         '确认记录不匹配，须重新确认')


def package(lock,mode):
    import design_policy
    return dict(aliases=design_policy.inspect(lock['body'])['legacyNames'],lock=lock['digest'],mode=mode,project=lock['body']['project'],
                stage=lock['body']['stage'],parent=lock['parent'],changed=bool(lock['changes']))


def verify_lock(lock):
    import contract
    contract.validate_lock(lock)
    receipt=lock.get('confirmation')
    need(receipt and receipt.get('mode') in MODES,'缺少 V3.1 本机确认，请重新审查原锁并确认')
    mode=receipt['mode']
    scope=package(lock,mode)
    while True:
        prior=receipt.get('prior')
        bound=dict(scope=scope,prior=digest(prior))
        if scope['aliases']:
            verify_record(receipt.get('legacy'),'legacy',bound)
            bound['legacy']=receipt['legacy']
        if scope['changed']:
            verify_record(receipt.get('change'),'change',bound)
            bound['change']=receipt['change']
        if not prior and (scope['stage']=='circuit' or scope['parent']):
            verify_record(receipt.get('selection'),'selection',bound)
            bound['selection']=receipt['selection']
        verify_record(receipt['decision'],scope['stage'],bound)
        if not prior:break
        need(prior['scope']['lock']==scope['parent'] and prior['scope']['mode']==mode,'原确认链不匹配')
        scope,receipt=prior['scope'],prior['receipt']
    return mode


def describe(body,mode):
    lines=[MODES[mode], '项目  '+body['project'], *body['requirements']['summary']]
    main=[];other=[]
    for ref,p in body['parts'].items():
        row='  '.join(str(x or '-') for x in [ref,p.get('manufacturerPart') or p.get('model'),
                                               p.get('lcsc'),p.get('package'),p.get('spec')])
        if 'pins' in p:
            row+='  '+', '.join(k+'='+str(v if v is not None else 'NC') for k,v in p['pins'].items())
        # Conservatively treat unfamiliar designators as user decisions.
        peripheral=(re.fullmatch(r'(R|C|L|FB|TP)\d+',ref,re.I) and mode!='all'
                    and ref not in body['requirements'].get('parts',{}))
        (other if peripheral else main).append(row)
    lines+=['\n主要器件（若与本人选择不符，请拒绝）',*main,'\n配套件（包括需复核的关键参数）',*other]
    if 'power' in body:lines+=['\n电源网络  '+', '.join(body.get('power',[]))]
    return '\n'.join(lines)


def authorize_lock(lock,parent,mode):
    if parent and parent.get('confirmation'):
        old=verify_lock(parent)
        mode=mode or old
        need(mode==old,'更改选择模式需单独重新审议')
    mode=mode or 'core'
    scope=package(lock,mode)
    stage=lock['body']['stage']
    context=describe(lock['body'],mode)
    import design_policy
    policy=design_policy.inspect(lock['body'])
    need(not policy['errors'],'；'.join(policy['errors']))
    context+='\n'+'\n'.join(policy['notices'])
    prior=None
    if parent and parent.get('confirmation'):
        prior=dict(scope=package(parent,mode),receipt=parent['confirmation'])
    receipt=dict(mode=mode,prior=prior)
    bound=dict(scope=scope,prior=digest(prior))
    if scope['aliases']:
        receipt['legacy']=confirm('legacy',bound,'仅限保留已有网络。新设计请拒绝并改用标准电源名。\n'+context)
        bound['legacy']=receipt['legacy']
    if lock['changes']:
        delta=json.dumps(lock['changes'],ensure_ascii=False,indent=2)
        receipt['change']=confirm('change',bound,'项目  '+scope['project']+'\n变更原因  '+lock['reason']+'\n'+delta+'\n'+context)
        bound['change']=receipt['change']
    if not prior and (stage=='circuit' or parent):
        receipt['selection']=confirm('selection',bound,'无有效选型确认，请重新核对完整选型\n'+context)
        bound['selection']=receipt['selection']
    receipt['decision']=confirm(stage,bound,context+'\n\n'+json.dumps(lock['body']['requirements'],ensure_ascii=False,indent=2))
    lock['confirmation']=receipt


def write(plan,session,out,name,folder,manifest,external):
    need(folder and manifest and external,'必须从已核验的预览发起写入')
    import board
    folder=Path(folder)
    need(external and board.load_checked(folder,manifest,external)==plan,'预检与实际方案不符')
    lock=intake.read(folder/'baseline.json')
    mode=verify_lock(lock)
    import design_policy
    need(not design_policy.inspect(lock['body'])['errors'],'功能依据或电源规则不通过')
    need(lock['body']['stage']=='circuit','缺少电路确认')
    bound=dict(target=name,session=session,out=str(out.resolve()),preview=str(folder.resolve()),
               manifest=manifest,lock=lock['digest'],geometry=digest(plan))
    warnings=intake.read(folder/'check.json')['warnings']
    detail=(f'仅在独立空会话中新建 {name}\n会话 {session}\n记录目录 {out.resolve()}\n'
            f'已审阅的图纸 {folder.resolve() / "preview.html"}\n预览摘要 {manifest}\n'
            f'器件 {len(plan["parts"])}，导线组 {len(plan["wires"])}\n'+'\n'.join(map(str,warnings)))
    receipt=confirm('write',bound,detail+'\n'+describe(lock['body'],mode))
    need(board.load_checked(folder,manifest,external)==plan and digest(plan)==bound['geometry'],'确认期间预览变化')
    verify_lock(lock)
    return receipt
