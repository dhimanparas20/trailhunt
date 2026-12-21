"""Django admin for checklists: shared items, personal items, tick progress."""

from django.contrib import admin

from .models import GeneralItem, ItemCompletion, PersonalItem


@admin.register(GeneralItem)
class GeneralItemAdmin(admin.ModelAdmin):
    list_display = ("name", "trek", "category", "assigned_to_display", "done", "quantity")
    list_filter = ("trek", "category", "done")
    search_fields = ("name", "trek__title")
    raw_id_fields = ("trek", "assigned_to", "created_by")

    @admin.display(description="Assigned to")
    def assigned_to_display(self, obj: GeneralItem) -> str:
        return obj.assigned_to.user.display_name if obj.assigned_to else "—"


class ItemCompletionInline(admin.TabularInline):
    model = ItemCompletion
    extra = 0
    fields = ("user", "checked", "checked_at")
    readonly_fields = ("checked_at",)
    raw_id_fields = ("user",)


@admin.register(PersonalItem)
class PersonalItemAdmin(admin.ModelAdmin):
    list_display = ("name", "trek", "category", "scope_display", "completions_display")
    list_filter = ("trek", "category", "applies_to_all")
    search_fields = ("name", "trek__title")
    raw_id_fields = ("trek", "member", "created_by")
    inlines = (ItemCompletionInline,)

    @admin.display(description="Scope")
    def scope_display(self, obj: PersonalItem) -> str:
        return "Everyone" if obj.applies_to_all else (obj.member.display_name if obj.member else "—")

    @admin.display(description="Packed by")
    def completions_display(self, obj: PersonalItem) -> str:
        total = obj.completions.count()
        packed = obj.completions.filter(checked=True).count()
        return f"{packed}/{total}"


@admin.register(ItemCompletion)
class ItemCompletionAdmin(admin.ModelAdmin):
    list_display = ("user_display", "item", "checked", "checked_at")
    list_filter = ("checked",)
    search_fields = ("item__name", "item__trek__title")
    raw_id_fields = ("item", "user")

    @admin.display(description="User")
    def user_display(self, obj: ItemCompletion) -> str:
        return obj.user.display_name
