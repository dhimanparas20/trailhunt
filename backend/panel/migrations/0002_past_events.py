"""Start the trace with what is already known: accounts, trips and joins."""

from django.db import migrations


def fill(apps, schema_editor):
    TraceEvent = apps.get_model("panel", "TraceEvent")
    User = apps.get_model("users", "User")
    Trek = apps.get_model("treks", "Trek")
    TrekMember = apps.get_model("treks", "TrekMember")

    rows = [TraceEvent(kind="SIGNUP", user_id=pk, at=at) for pk, at in User.objects.values_list("pk", "date_joined")]
    rows += [
        TraceEvent(kind="TRIP_CREATED", user_id=by, trek_id=pk, label=title[:160], at=at)
        for pk, by, title, at in Trek.objects.values_list("pk", "created_by_id", "title", "created_at")
    ]
    members = TrekMember.objects.exclude(role="HOST").values_list(
        "user_id", "trek_id", "trek__title", "joined_at", "left_at"
    )
    for user, trek, title, joined, left in members:
        rows.append(TraceEvent(kind="JOINED", user_id=user, trek_id=trek, label=title[:160], at=joined))
        if left:
            rows.append(TraceEvent(kind="LEFT", user_id=user, trek_id=trek, label=title[:160], at=left))
    TraceEvent.objects.bulk_create(rows, batch_size=1000)


class Migration(migrations.Migration):
    dependencies = [("panel", "0001_initial"), ("treks", "0024_date_options"), ("users", "0010_lock_demo_accounts")]
    operations = [migrations.RunPython(fill, migrations.RunPython.noop)]
