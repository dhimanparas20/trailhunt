"""Django admin for Q&A (moderation for the platform super admin)."""

from django.contrib import admin

from .models import Question, Reply


class ReplyInline(admin.TabularInline):
    model = Reply
    extra = 0
    fields = ("author", "body", "is_answer", "created_at")
    readonly_fields = ("created_at",)
    raw_id_fields = ("author",)


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("trek", "author_display", "body_preview", "is_hidden", "created_at")
    list_filter = ("trek", "is_hidden")
    search_fields = ("body", "trek__title")
    raw_id_fields = ("trek", "author")
    inlines = (ReplyInline,)

    @admin.display(description="Author")
    def author_display(self, obj: Question) -> str:
        return obj.author.display_name

    @admin.display(description="Question")
    def body_preview(self, obj: Question) -> str:
        return obj.body[:60]


@admin.register(Reply)
class ReplyAdmin(admin.ModelAdmin):
    list_display = ("question_preview", "author_display", "is_answer", "created_at")
    list_filter = ("is_answer",)
    search_fields = ("body", "question__body")
    raw_id_fields = ("question", "author")

    @admin.display(description="Question")
    def question_preview(self, obj: Reply) -> str:
        return obj.question.body[:50]

    @admin.display(description="Author")
    def author_display(self, obj: Reply) -> str:
        return obj.author.display_name
