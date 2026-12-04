from design.drafts import label
from design.revisions import has_temporary_revision
from handoff.bindings import save_bindings
from handoff.receipts import canonical, find_receipt, latest_receipt_number, save_receipt
from handoff.reconcile import project_bindings, reconcile_operations
from paper.intake import verify_issue_identity
from paper.sheets import get_sheet
from web_support import Problem


def formal_result(db, class_id, sheet_id):
    sheet = get_sheet(db, class_id, sheet_id)
    result = project_bindings(db, sheet)
    result['receipt_number'] = latest_receipt_number(db, class_id, sheet_id)
    return result


def _is_trial_batch(db, batch):
    class_id = batch.get('class_id') if isinstance(batch, dict) else None
    return isinstance(class_id, str) and has_temporary_revision(db, class_id)


def _reject(db, batch, message, *, cross_check=False):
    """试校班的核对冲突返回 409；普通班保持 400。"""
    if _is_trial_batch(db, batch):
        prefix = '回交依据核对未通过，整批退回：' if cross_check else ''
        raise Problem(409, prefix + message)
    raise ValueError(message)


def accept_batch(db, batch):
    batch_id = label(batch.get('batch_id'), '批次号')
    with db:
        db.execute('BEGIN IMMEDIATE')
        existing = find_receipt(db, batch_id)
        if existing:
            if canonical(batch) != existing.request:
                _reject(db, batch, '原批号与首次受理内容不符')
            return existing.payload()
        try:
            issue = verify_issue_identity(db, batch.get('issue_id'), batch.get('class_id'),
                                          batch.get('sheet_id'))
            changes = reconcile_operations(db, issue, batch_id, batch.get('operations'))
        except Problem:
            raise
        except LookupError:
            _reject(db, batch, '无法核定回交原纸或领取资料', cross_check=True)
            raise
        except ValueError as exc:
            _reject(db, batch, str(exc), cross_check=True)
            raise
        save_bindings(db, issue.class_id, issue.sheet_id, changes)
        sheet = get_sheet(db, issue.class_id, issue.sheet_id)
        formal = project_bindings(db, sheet)
        return save_receipt(db, batch, formal).payload()
