"""Performance views: review cycles (HR), a 'my reviews' hub for employees and
managers, goals, and review detail/edit/acknowledge."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .. import audit
from ..forms import GoalForm, ReviewCycleForm, ReviewForm
from ..models import Goal, Review, ReviewCycle
from ..policies import (
    can_acknowledge_review,
    can_edit_goal,
    can_edit_review,
    can_manage_cycles,
    can_view_review,
    profile_for,
)
from ..services_perf import acknowledge_review, close_cycle, launch_cycle, save_goal, submit_review


@login_required
def cycles(request):
    if not (can_manage_cycles(request.user) or request.user.has_perm("core.view_reviewcycle")):
        raise PermissionDenied
    cycles = ReviewCycle.objects.annotate(
        total=Count("reviews"),
        done=Count("reviews", filter=~Q(reviews__status="pending")))
    return render(request, "core/perf/cycles.html", {
        "section": "performance", "cycles": cycles,
        "can_manage": can_manage_cycles(request.user)})


@login_required
def cycle_form(request):
    if not can_manage_cycles(request.user):
        raise PermissionDenied
    form = ReviewCycleForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.instance.created_by = request.user
        cycle = form.save()
        audit.record("created", cycle)
        messages.success(request, "Review cycle created. Launch it to open reviews.")
        return redirect("cycle_detail", pk=cycle.pk)
    return render(request, "core/form.html", {"form": form, "section": "performance",
                  "title": "New review cycle", "cancel_url": reverse("cycles")})


@login_required
def cycle_detail(request, pk):
    cycle = get_object_or_404(ReviewCycle, pk=pk)
    if not (can_manage_cycles(request.user) or request.user.has_perm("core.view_reviewcycle")):
        raise PermissionDenied
    reviews = cycle.reviews.select_related("employee", "reviewer")
    stats = reviews.aggregate(
        total=Count("id"),
        submitted=Count("id", filter=~Q(status="pending")),
        avg=Avg("overall_rating", filter=Q(overall_rating__gt=0)))
    return render(request, "core/perf/cycle_detail.html", {
        "section": "performance", "cycle": cycle, "reviews": reviews, "stats": stats,
        "can_manage": can_manage_cycles(request.user)})


@login_required
def launch_cycle_view(request, pk):
    cycle = get_object_or_404(ReviewCycle, pk=pk)
    try:
        created = launch_cycle(request.user, cycle)
    except (PermissionDenied, ValidationError) as e:
        messages.error(request, e.messages[0] if isinstance(e, ValidationError) else "Not allowed.")
    else:
        messages.success(request, f"Cycle launched. {created} review(s) opened.")
    return redirect("cycle_detail", pk=pk)


@login_required
def close_cycle_view(request, pk):
    cycle = get_object_or_404(ReviewCycle, pk=pk)
    try:
        close_cycle(request.user, cycle)
    except PermissionDenied:
        raise PermissionDenied from None
    messages.success(request, "Cycle closed.")
    return redirect("cycle_detail", pk=pk)


@login_required
def my_reviews(request):
    """An employee's own reviews plus the reviews they owe as a manager."""
    profile = profile_for(request.user)
    if profile is None:
        raise PermissionDenied
    own = Review.objects.filter(employee=profile).select_related("cycle", "reviewer")
    to_give = Review.objects.filter(reviewer=profile, kind="manager").exclude(employee=profile).select_related(
        "cycle", "employee")
    goals = profile.goals.select_related("cycle")
    return render(request, "core/perf/my_reviews.html", {
        "section": "performance", "own": own, "to_give": to_give, "goals": goals, "profile": profile})


@login_required
def review_detail(request, pk):
    review = get_object_or_404(Review.objects.select_related("cycle", "employee", "reviewer"), pk=pk)
    if not can_view_review(request.user, review):
        raise PermissionDenied
    return render(request, "core/perf/review_detail.html", {
        "section": "performance", "review": review,
        "can_edit": can_edit_review(request.user, review),
        "can_acknowledge": can_acknowledge_review(request.user, review),
        "goals": review.employee.goals.filter(Q(cycle=review.cycle) | Q(cycle__isnull=True))})


@login_required
def review_edit(request, pk):
    review = get_object_or_404(Review.objects.select_related("cycle", "employee", "reviewer"), pk=pk)
    if not can_edit_review(request.user, review):
        raise PermissionDenied
    form = ReviewForm(request.POST or None, instance=review)
    if request.method == "POST" and form.is_valid():
        form.save()
        if request.POST.get("action") == "submit":
            try:
                submit_review(request.user, review)
            except ValidationError as e:
                form.add_error(None, e)
            else:
                messages.success(request, "Review submitted.")
                return redirect("review_detail", pk=pk)
        else:
            messages.success(request, "Draft saved.")
            return redirect("review_detail", pk=pk)
    return render(request, "core/perf/review_edit.html", {
        "section": "performance", "form": form, "review": review,
        "goals": review.employee.goals.filter(Q(cycle=review.cycle) | Q(cycle__isnull=True))})


@login_required
def acknowledge_review_view(request, pk):
    review = get_object_or_404(Review, pk=pk)
    try:
        acknowledge_review(request.user, review)
    except PermissionDenied:
        raise PermissionDenied from None
    messages.success(request, "Review acknowledged.")
    return redirect("review_detail", pk=pk)


@login_required
def goals(request):
    profile = profile_for(request.user)
    if profile is None:
        raise PermissionDenied
    mine = profile.goals.select_related("cycle")
    # Managers also see their reports' goals.
    team = Goal.objects.filter(employee__manager=profile).select_related("employee", "cycle")
    return render(request, "core/perf/goals.html", {
        "section": "performance", "mine": mine, "team": team, "is_manager": team.exists()})


@login_required
def goal_form(request, pk=None):
    profile = profile_for(request.user)
    goal = get_object_or_404(Goal, pk=pk) if pk else None
    if goal and not can_edit_goal(request.user, goal):
        raise PermissionDenied
    if goal is None and profile is None:
        raise PermissionDenied
    form = GoalForm(request.POST or None, instance=goal)
    if request.method == "POST" and form.is_valid():
        if goal is None:
            form.instance.employee = profile
        try:
            save_goal(request.user, form.instance, request.user)
        except ValidationError as e:
            for field, errs in getattr(e, "message_dict", {"__all__": e.messages}).items():
                form.add_error(field if field in form.fields else None, errs)
        else:
            messages.success(request, f"Goal {'updated' if pk else 'created'}.")
            return redirect("goals")
    return render(request, "core/form.html", {"form": form, "section": "performance",
                  "title": ("Edit goal" if pk else "New goal"), "cancel_url": reverse("goals")})
