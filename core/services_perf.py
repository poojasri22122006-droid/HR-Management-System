"""Performance operations: launching a review cycle, submitting self/manager
reviews, acknowledging, and goal progress. Transactional; emit audit + notifications."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import audit
from .models import Employee, Review, ReviewCycle
from .policies import can_acknowledge_review, can_edit_review, can_manage_cycles
from .services_hr import notify_employee


@transaction.atomic
def launch_cycle(user, cycle):
    """Activate a cycle and create the pending self + manager reviews for every
    active employee. Idempotent: re-running only fills gaps."""
    if not can_manage_cycles(user):
        raise PermissionDenied
    cycle = ReviewCycle.objects.select_for_update().get(pk=cycle.pk)
    if cycle.status == ReviewCycle.Status.CLOSED:
        raise ValidationError("A closed cycle cannot be launched.")
    created = 0
    for emp in Employee.objects.filter(status=Employee.Status.ACTIVE).select_related("manager", "user"):
        _, made = Review.objects.get_or_create(cycle=cycle, employee=emp, kind=Review.Kind.SELF,
                                               defaults={"reviewer": emp})
        created += int(made)
        if made and emp.user_id:
            notify_employee(emp, f"Your self-review for {cycle.name} is open.",
                            reverse("my_reviews"))
        # Manager review only where there is a manager.
        if emp.manager_id:
            _, made_m = Review.objects.get_or_create(cycle=cycle, employee=emp, kind=Review.Kind.MANAGER,
                                                     defaults={"reviewer": emp.manager})
            created += int(made_m)
            if made_m and emp.manager.user_id:
                notify_employee(emp.manager, f"You have a review to complete for {emp.full_name} ({cycle.name}).",
                                reverse("my_reviews"))
    if cycle.status != ReviewCycle.Status.ACTIVE:
        cycle.status = ReviewCycle.Status.ACTIVE
        cycle.launched_at = timezone.now()
        cycle.save()
    audit.record("launched", cycle, changes={"reviews_created": ["", str(created)]})
    return created


@transaction.atomic
def close_cycle(user, cycle):
    if not can_manage_cycles(user):
        raise PermissionDenied
    cycle = ReviewCycle.objects.select_for_update().get(pk=cycle.pk)
    cycle.status = ReviewCycle.Status.CLOSED
    cycle.save()
    audit.record("closed", cycle)
    return cycle


@transaction.atomic
def submit_review(user, review):
    review = Review.objects.select_for_update().select_related("cycle", "employee__user",
                                                              "reviewer__user").get(pk=review.pk)
    if not can_edit_review(user, review):
        raise PermissionDenied
    if review.cycle.status != ReviewCycle.Status.ACTIVE:
        raise ValidationError("This review cycle is not active.")
    if review.overall_rating == 0:
        raise ValidationError("Please give an overall rating before submitting.")
    review.mark_submitted()
    review.save()
    audit.record("submitted", review, changes={"rating": ["", str(review.overall_rating)]})
    if review.kind == Review.Kind.MANAGER and review.employee.user_id:
        notify_employee(review.employee, f"Your manager review for {review.cycle.name} is ready to read.",
                        reverse("review_detail", args=[review.pk]))
    elif review.kind == Review.Kind.SELF and review.employee.manager and review.employee.manager.user_id:
        notify_employee(review.employee.manager,
                        f"{review.employee.full_name} submitted their self-review for {review.cycle.name}.",
                        reverse("my_reviews"))
    return review


@transaction.atomic
def acknowledge_review(user, review):
    review = Review.objects.select_for_update().get(pk=review.pk)
    if not can_acknowledge_review(user, review):
        raise PermissionDenied
    review.status = Review.Status.ACKNOWLEDGED
    review.acknowledged_at = timezone.now()
    review.save()
    audit.record("acknowledged", review)
    return review


@transaction.atomic
def save_goal(user, goal, actor):
    """Create or update a goal; keeps status and progress consistent."""
    # Keep status consistent with progress (validation below rejects >100).
    if goal.progress == 100:
        goal.status = goal.Status.COMPLETED
    elif 0 < goal.progress < 100 and goal.status == goal.Status.NOT_STARTED:
        goal.status = goal.Status.IN_PROGRESS
    if goal.pk is None:
        goal.created_by = actor
    goal.full_clean()
    goal.save()
    return goal
