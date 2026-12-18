from django.urls import path

from apps.lounge import views

app_name = "lounge"

urlpatterns = [
    path("posts", views.PostListCreateView.as_view(), name="post-list"),
    path("posts/<int:post_id>", views.PostDetailView.as_view(), name="post-detail"),
    path(
        "posts/<int:post_id>/comments",
        views.PostCommentListCreateView.as_view(),
        name="post-comments",
    ),
    path("posts/<int:post_id>/like", views.PostLikeView.as_view(), name="post-like"),
    path(
        "posts/<int:post_id>/accepted-comment",
        views.PostAcceptedCommentView.as_view(),
        name="post-accepted-comment",
    ),
    path("comments/<int:comment_id>", views.CommentDetailView.as_view(), name="comment-detail"),
]
