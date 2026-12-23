"""Ролі адмінки maschtab.com (Юрій 23.12.2026). Усі перевірки прав ідуть через цей файл.

  superadmin  Юрій: усе, зокрема призначає модератора. Створюється лише командою на сервері.
  moderator   головна редакторка: призначає адмінів і журналістів + усе, що може адмін.
  admin       випусковий редактор: публікує, повертає на доопрацювання, виправляє і знімає новини.
  journalist  пише матеріали і надсилає їх на перевірку; публікувати не може.
"""
NAMES = {'superadmin': 'Суперадмін', 'moderator': 'Модератор', 'admin': 'Адмін', 'journalist': 'Журналіст'}
# кого може створювати, змінювати й вимикати кожна роль
MANAGES = {'superadmin': ('moderator', 'admin', 'journalist'), 'moderator': ('admin', 'journalist'), 'admin': (), 'journalist': ()}
EDITORS = ('superadmin', 'moderator', 'admin')


def can_edit(role): return role in EDITORS


def can_manage(actor, target): return target in MANAGES.get(actor, ())


def can_assign(actor, old, new):
    """Змінити роль old -> new можна, лише якщо обидві ролі підпорядковані тому, хто змінює."""
    return can_manage(actor, old) and can_manage(actor, new)
