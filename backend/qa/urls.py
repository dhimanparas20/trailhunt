"""Q&A routes (mounted at /api/v1/)."""

from rest_framework.routers import DefaultRouter

from .views import QuestionViewSet, ReplyViewSet

router = DefaultRouter()
router.register(r"treks/(?P<trek_slug>[^/.]+)/questions", QuestionViewSet, basename="trek-questions")
router.register(
    r"treks/(?P<trek_slug>[^/.]+)/questions/(?P<question_pk>\d+)/replies",
    ReplyViewSet,
    basename="question-replies",
)

urlpatterns = router.urls
