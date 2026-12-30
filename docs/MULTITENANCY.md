# Multi-tenancy

PeopleHub is a **shared-database, shared-schema** multi-tenant SaaS: every
company ("organization") lives in the same database, and every tenant-owned row
carries an `organization` foreign key. Isolation is enforced in three layers so
a bug in any one of them is not enough to leak data across tenants.

## The tenant

`Organization` is the tenant (name, unique `slug` for the workspace address,
plan, country, currency, seat limit). `Membership` ties a Django user to exactly
one organization; it is how a request knows which tenant it is for.

## Layer 1 — request resolution (`core.middleware.TenantMiddleware`)

After authentication, the middleware resolves the current organization from the
user's `Membership` (or their employee profile) and publishes it on a
thread-local for the duration of the request. A superuser with no membership is
left *unscoped* so they can administer every tenant. The thread-local is restored
to its previous value afterwards, so nothing leaks between requests on a reused
worker.

## Layer 2 — automatic query scoping (`core.tenancy`)

Every tenant-owned model inherits `TenantOwned`, whose default manager filters to
the current organization automatically:

```python
Employee.objects.all()        # only the current tenant's employees
Employee.all_objects.all()    # escape hatch: every tenant (admin/offline use)
```

When no tenant is active (migrations, management commands, a superuser) queries
are unscoped, so administrative and offline code still works. `all_objects` is
the declared `base_manager_name`, so Django's internal operations (cascades,
validation, serialization) are never silently narrowed.

## Layer 3 — write stamping

A `pre_save` signal stamps `organization` onto every new row — from the active
request tenant, or, failing that, **inherited from the row's parent** (a leave
request takes its employee's tenant, an interview its application's). A row can
therefore never be filed under the wrong tenant, whatever a model's own `save()`
does.

## Per-tenant uniqueness

Fields that were globally unique are unique **per organization**: two companies
can both have an "Engineering" department, an employee `EMP001`, or a `casual`
leave type. This is enforced with composite `UniqueConstraint(["organization",
…])` at the database level.

## What is proven by tests

`core/tests/test_tenancy.py` asserts that:

- a queryset only ever returns the current tenant's rows;
- new rows are stamped with the active tenant;
- the same name/ID is allowed across tenants but still rejected within one;
- a logged-in admin gets **404** for another tenant's record and never sees it
  in a list;
- signup provisions an `Organization`, an owner account (HR Admin) and a
  `Membership` atomically.

## Deliberate scope

Audit entries for system events with no tenant (e.g. a failed login for an
unknown user) are stored with a null organization and read through the unscoped
`AuditLog.all_objects`. Data-event audit is tenant-scoped like everything else.
