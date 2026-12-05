from dataclasses import asdict

from handoff.lineage import LineageError, read_cut_lineage
from handoff.register import SealedBook, append_book, find_mount_handoff
from mount.release import read_fixed_mount
from proof.intake import transaction


class HandoffRejected(ValueError):
    pass


def seal_handoff(db, mount_ids) -> SealedBook:
    mounts = tuple(mount_ids)
    if not mounts or any(type(item) is not int or item <= 0 for item in mounts):
        raise HandoffRejected('请提供有效的待交成件清单')
    if len(set(mounts)) != len(mounts):
        raise HandoffRejected('同一成件只能列一次')
    with transaction(db):
        entries = []
        for mount_id in mounts:
            if find_mount_handoff(db, mount_id) is not None:
                raise HandoffRejected(f'成件 {mount_id} 已交班')
            try:
                mount = read_fixed_mount(db, mount_id)
                lineage = read_cut_lineage(db, mount.pickup_id)
            except (KeyError, LineageError) as error:
                raise HandoffRejected(f'成件 {mount_id} 未固定或出处不可核实') from error
            if lineage.piece_id != mount.piece_id or mount.trial.pickup_id != lineage.pickup_id:
                raise HandoffRejected(f'成件 {mount_id} 的试装与实取片不匹配')
            entries.append({'mount_id': mount.id, 'trial_id': mount.trial.id,
                            'orientation': int(mount.trial.orientation),
                            'window': asdict(mount.trial.window), 'lineage': asdict(lineage)})
        return append_book(db, entries)
