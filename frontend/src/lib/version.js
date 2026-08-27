// Doit rester synchronisé avec backend/version.py (APP_VERSION).
// Le bundle React est figé au build de l'image Docker : si ces deux versions
// diffèrent, c'est qu'une image n'a pas été reconstruite.
export const APP_VERSION = "2.12.0";
export const BUILD_DATE = "2026-06-30";
