"""Performance management: cycle launch, self/manager reviews, acknowledgement,
goals, and access scoping."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from ..models import Goal, Review, ReviewCycle
from ..services_perf import acknowledge_review, launch_cycle, save_goal, submit_review
from .base import HRTestCase


class PerfBase(HRTestCase):
    def setUp(self):
        super().setUp()
        self.cycle = ReviewCycle.objects.create(
            name="H1", period_start=self.today.replace(month=1, day=1),
            period_end=self.today.replace(month=6, day=30))


class CycleTests(PerfBase):
    def test_launch_creates_self_and_manager_reviews(self):
        launch_cycle(self.hr, self.cycle)
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, "active")
        # worker has a manager (boss) -> self + manager; boss/other -> self only.
        self.assertEqual(Review.objects.filter(cycle=self.cycle, employee=self.worker).count(), 2)
        self.assertEqual(Review.objects.filter(cycle=self.cycle, employee=self.other, kind="manager").count(), 0)

    def test_launch_is_idempotent(self):
        launch_cycle(self.hr, self.cycle)
        first = Review.objects.filter(cycle=self.cycle).count()
        launch_cycle(self.hr, self.cycle)
        self.assertEqual(Review.objects.filter(cycle=self.cycle).count(), first)

    def test_non_admin_cannot_launch(self):
        with self.assertRaises(PermissionDenied):
            launch_cycle(self.worker.user, self.cycle)

    def test_period_end_before_start_rejected(self):
        c = ReviewCycle(name="bad", period_start=self.today, period_end=self.today.replace(year=self.today.year - 1))
        with self.assertRaises(ValidationError):
            c.full_clean()


class ReviewFlowTests(PerfBase):
    def setUp(self):
        super().setUp()
        launch_cycle(self.hr, self.cycle)
        self.self_review = Review.objects.get(cycle=self.cycle, employee=self.worker, kind="self")
        self.mgr_review = Review.objects.get(cycle=self.cycle, employee=self.worker, kind="manager")

    def test_worker_submits_own_self_review(self):
        self.self_review.overall_rating = 4
        self.self_review.save()
        submit_review(self.worker.user, self.self_review)
        self.self_review.refresh_from_db()
        self.assertEqual(self.self_review.status, "submitted")
        self.assertIsNotNone(self.self_review.submitted_at)

    def test_submit_requires_rating(self):
        with self.assertRaises(ValidationError):
            submit_review(self.worker.user, self.self_review)

    def test_worker_cannot_edit_managers_review(self):
        from ..policies import can_edit_review
        self.assertFalse(can_edit_review(self.worker.user, self.mgr_review))

    def test_manager_submits_and_worker_acknowledges(self):
        self.mgr_review.overall_rating = 5
        self.mgr_review.save()
        submit_review(self.boss.user, self.mgr_review)
        self.mgr_review.refresh_from_db()
        self.assertEqual(self.mgr_review.status, "submitted")
        acknowledge_review(self.worker.user, self.mgr_review)
        self.mgr_review.refresh_from_db()
        self.assertEqual(self.mgr_review.status, "acknowledged")

    def test_outsider_cannot_acknowledge(self):
        self.mgr_review.overall_rating = 3
        self.mgr_review.status = "submitted"
        self.mgr_review.save()
        with self.assertRaises(PermissionDenied):
            acknowledge_review(self.other.user, self.mgr_review)

    def test_cannot_submit_into_closed_cycle(self):
        self.cycle.status = "closed"
        self.cycle.save()
        self.self_review.overall_rating = 3
        self.self_review.save()
        with self.assertRaises(ValidationError):
            submit_review(self.worker.user, self.self_review)

    def test_unique_review_per_kind(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Review.objects.create(cycle=self.cycle, employee=self.worker, kind="self")


class GoalTests(PerfBase):
    def test_progress_100_marks_completed(self):
        g = Goal(employee=self.worker, title="Ship it", progress=100)
        save_goal(self.worker.user, g, self.worker.user)
        g.refresh_from_db()
        self.assertEqual(g.status, "completed")

    def test_progress_over_100_rejected(self):
        g = Goal(employee=self.worker, title="x", progress=150)
        with self.assertRaises(ValidationError):
            save_goal(self.worker.user, g, self.worker.user)

    def test_manager_can_view_report_goal(self):
        from ..policies import can_edit_goal
        g = Goal.objects.create(employee=self.worker, title="y")
        self.assertTrue(can_edit_goal(self.boss.user, g))
        self.assertFalse(can_edit_goal(self.other.user, g))


class PerfViewTests(PerfBase):
    def test_my_reviews_page(self):
        launch_cycle(self.hr, self.cycle)
        self.login(self.worker.user)
        self.assertEqual(self.client.get(reverse("my_reviews")).status_code, 200)

    def test_cycles_requires_permission(self):
        self.login(self.other.user)
        self.assertEqual(self.client.get(reverse("cycles")).status_code, 403)

    def test_admin_sees_cycles(self):
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("cycles")).status_code, 200)

    def test_launch_via_view(self):
        self.login(self.hr)
        self.post("launch_cycle", self.cycle.pk)
        self.assertTrue(Review.objects.filter(cycle=self.cycle).exists())
