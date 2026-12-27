"""Offline schematic checks. No interactive approval or user receipts."""
from pathlib import Path
import intake
from intake import need, digest
import contract
import design_policy


def verify_lock(lock):
    contract.validate_lock(lock)
    policy=design_policy.inspect(lock['body'])
    need(not policy['errors'],'；'.join(policy['errors']))
    return policy


def write(plan,session,out,name,folder,manifest,external):
    need(folder and manifest and external,'必须从已核验的预览发起写入')
    import board
    folder=Path(folder)
    need(external and board.load_checked(folder,manifest,external)==plan,'预检与实际方案不符')
    lock=intake.read(folder/'baseline.json')
    verify_lock(lock)
    need(lock['body']['stage']=='circuit','缺少电路锁')
    return dict(stage='write',target=name,session=session,out=str(out.resolve()),
                preview=str(folder.resolve()),manifest=manifest,lock=lock['digest'],
                geometry=digest(plan))
