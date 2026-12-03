# Milestone 3 Work Plan

**Deadline:** 11 December 2026, 23:59 (Ninova)

Milestone 3 requires: all tables implemented, the database populated, the Flask
application connected, and the main routes working with raw SQL. Each member
keeps working on the tables and requirements assigned in Milestone 2.

## Status at the TA meeting

| Item | Status |
|------|--------|
| Flask skeleton, connection pool, `/health` | Done (Mehmet Ali Türkoğlu) |
| `schema/01_role_user.sql` (Role, "User") | Done (Giray Saygı) |
| User CRUD in raw SQL (`queries/user_crud.sql`, `repositories/users.py`) | Done (Giray Saygı) |
| First page reading data with raw SQL (`GET /users`) | Done (Giray Saygı) |
| User seed data (`seed/seed_users.py`) | Done (Giray Saygı) |
| Q-07 role statistics (`queries/q07_role_statistics.sql`) | Written; runs once ClothingItem and Outfit exist |
| Remaining schema files, CRUD, seed data and queries | See the table below |

## Remaining tasks per member

| Member | Tables | Milestone 3 tasks | Queries |
|--------|--------|-------------------|---------|
| Giray Saygı | Role, "User" | Register, login, logout routes with Flask sessions; role-based route protection (decorator); profile page; admin user management page; admin statistics page using Q-07 | Q-07 |
| Mehmet Ali Türkoğlu | Category, Brand, Season | Schema file; seed from Kaggle; moderator pages for categories, brands and seasons; wardrobe summary page | Q-01 |
| Hasan Basri Ayvat | ClothingItem, Color, Occasion | Schema files; Kaggle item seed; add / edit / delete item pages with photo upload; filter page; color palette page | Q-02, Q-08 |
| Yusuf Yiğit Yıldırım | Outfit, OutfitItem | Schema file; outfit seed; create / edit / delete outfit in one transaction; favorites; public outfit feed and moderation | Q-03, Q-04 |
| Mehmet Akgündoğdu | OutfitPlan, WearLog | Schema file; plan and wear-log seed; calendar page; mark-as-worn transaction; usage statistics page | Q-05, Q-06 |

## Order of work

1. All schema files merged and running in order (`01` → `06`) on everyone's machine.
2. Seed scripts in foreign-key order: users → reference data → items → outfits → plans and wear logs.
3. Authentication (login / session / role check), because every protected page depends on it.
4. CRUD pages per member, then the complex-query pages.
5. Milestone 3 report: screenshots, SQL snippets and each member's commits.

## Team rules

- Everyone commits from their own GitHub account, on their own branch, and opens a pull request to `main`.
- All SQL is parameterized raw SQL through `db.get_db_connection()`; no ORM.
- Never commit `.env` or the Kaggle dataset files.
