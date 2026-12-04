from design.drafts import Draft, label
from design.revisions import (has_temporary_revision, load_current_revision,
                              save_revision, set_current_revision)
from design.register import check_registration, compare_drafts
from paper.sheets import list_class_widths
from web_support import Problem


def preview_revision(db, draft):
    check_registration(draft, list_class_widths(db, draft.class_id))
    try:
        previous = load_current_revision(db, draft.class_id)
    except LookupError:
        previous = None
    return {
        'draft': draft.payload(),
        'previous_revision': previous.revision_id if previous else None,
        'differences': compare_drafts(previous, draft),
    }


def publish_revision(db, draft):
    with db:
        db.execute('BEGIN IMMEDIATE')
        if draft.temporary and has_temporary_revision(db, draft.class_id):
            raise Problem(409, '试校班只能发行一份临时稿')
        result = preview_revision(db, draft)
        published = save_revision(db, draft)
        set_current_revision(db, published)
        result['draft'] = published.payload()
    return result
