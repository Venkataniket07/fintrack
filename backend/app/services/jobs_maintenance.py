"""The app's own housekeeping jobs. Importing this module registers their handlers."""

from datetime import timedelta

from app import config
from app.repo import jobs as repo
from app.services.jobs import Context, register


@register("jobs.prune")
def prune(ctx: Context) -> None:
    """Delete finished jobs and their history once they are older than `JOB_HISTORY_DAYS`."""
    before = repo.stamp(ctx.now() - timedelta(days=config.JOB_HISTORY_DAYS))
    with ctx.chunk():
        repo.prune(ctx.conn, before)
