"""试校临时稿退档办理。

退档只针对带临时标记的稿次，且必须满足：
- 稿号确实存在（未知稿号由 load_revision 抛 LookupError → 404）；
- 目标稿是临时稿（常规稿不能退档 → 409）；
- 临时稿已不是本班现行稿（先发行替换常规稿 → 409）；
- 本班尚未受理任何回交批（已有核收 → 409）。

退档是持久标记：重开带班台后 GET /revision 仍以 409 说明已退档，
旧领件的 GET /issue 同样拒绝提供原内容；内部核对已受理/在途依据时
仍可读取稿次行，正式事实只来自已入账的色位绑定与原执。
"""
from design.drafts import label
from design.revisions import (load_revision, load_current_revision_id,
                              mark_revision_retired)
from handoff.receipts import class_has_receipt
from web_support import Problem


def retire_temporary(db, class_id, revision_id):
    class_id = label(class_id, '班次')
    revision_id = label(revision_id, '稿号')
    with db:
        db.execute('BEGIN IMMEDIATE')
        draft = load_revision(db, class_id, revision_id)
        if not draft.temporary:
            raise Problem(409, f'稿号 {revision_id} 是常规稿，不能按临时稿退档')
        current_id = load_current_revision_id(db, class_id)
        if current_id == revision_id:
            raise Problem(409, '临时稿仍是现行稿，请先发行更换的常规稿后再退档')
        if class_has_receipt(db, class_id):
            raise Problem(409, '本班已经受理回交，不能退档临时稿')
        mark_revision_retired(db, class_id, revision_id)
    return {'class_id': class_id, 'revision_id': revision_id, 'status': 'retired'}
