"""Changes the password of a PostgreSQL account and checks that Odoo can still connect.

Run it with ChangeDatabasePassword.bat. Passwords are typed here: never shown, never written on a command line.
PostgreSQL receives the new one already encrypted (SCRAM), so it cannot appear in its log.
When Odoo uses this account, odoo.conf is updated in the same operation, and everything is put back if a check fails.
"""
import argparse
import configparser
import getpass
import re
import socket
import sys

import psycopg2
from psycopg2 import extensions, sql

MINIMUM = 12


class Refused(Exception):
    """Nothing was changed, or everything was put back."""


def read_config(path):
    parser = configparser.RawConfigParser()
    if not parser.read(path, encoding='utf-8'):
        raise Refused(f'{path} does not exist.')
    return dict(parser['options'])


def connect(options, user, password):
    try:
        return psycopg2.connect(host=options['db_host'], port=options['db_port'], dbname='postgres', user=user, password=password, connect_timeout=10)
    except UnicodeDecodeError:  # a refusal written in the language of Windows, which psycopg2 cannot read
        raise psycopg2.OperationalError('connection refused') from None


def accepted(options, user, password):
    try:
        connect(options, user, password).close()
        return True
    except psycopg2.OperationalError:
        return False


def set_password(connection, account, password):
    encrypted = extensions.encrypt_password(password, account, scope=connection, algorithm='scram-sha-256')
    with connection, connection.cursor() as cursor:
        cursor.execute(sql.SQL('ALTER ROLE {} PASSWORD %s').format(sql.Identifier(account)), [encrypted])


def check_new(account, current, new):
    if len(new) < MINIMUM:
        raise Refused(f'The new password needs at least {MINIMUM} characters.')
    if not re.fullmatch(r'[!-~]+', new):
        raise Refused('Use letters without accents, digits and signs, without spaces.')
    if new == current or account.lower() in new.lower() or new.lower() in ('openpgpwd', 'change_me'):
        raise Refused('Choose a password that is not the current one, a default one, or built on the account name.')


def change(path, account, current, new):
    options = read_config(path)
    used_by_odoo = account == options['db_user']
    check_new(account, current, new)
    if not accepted(options, options['db_user'], options['db_password']):
        raise Refused(f'Odoo cannot connect with {path} at this moment. Correct this first.')
    if used_by_odoo:
        with socket.socket() as probe:
            if probe.connect_ex(('127.0.0.1', int(options.get('http_port', 8069)))) == 0:
                raise Refused('Odoo uses this account. Run Stop.bat first, then start again.')
    try:
        connection = connect(options, account, current)  # stays open: it can put the old password back
    except psycopg2.OperationalError:
        raise Refused(f'PostgreSQL refused the current password of {account}.') from None
    with open(path, encoding='utf-8', newline='') as file:
        before = file.read()
    try:
        if used_by_odoo:
            after, count = re.subn(r'(?m)^(\s*db_password\s*=)[^\r\n]*', lambda match: f'{match[1]} {new}', before)
            if count != 1:
                raise Refused(f'{path} must contain exactly one db_password line.')
        set_password(connection, account, new)
        if used_by_odoo:
            write(path, after)
        saved = read_config(path)
        if not accepted(options, account, new):
            raise Refused('The new password was not accepted.')
        if not accepted(saved, saved['db_user'], saved['db_password']):
            raise Refused('Odoo could no longer connect.')
    except BaseException as error:
        set_password(connection, account, current)
        write(path, before)
        raise Refused(f'{error} The previous password was put back.') from error
    finally:
        connection.close()
    return used_by_odoo, accepted(options, account, current)


def write(path, text):
    """Writes in place: a new file would lose the access rights of odoo.conf."""
    with open(path, 'w', encoding='utf-8', newline='') as file:
        file.write(text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('-Config', default=r'C:\odoo-custom-addons\odoo.conf')
    parser.add_argument('-Account', default='openpg')
    arguments = parser.parse_args()
    try:
        odoo_account = read_config(arguments.Config)['db_user']
        print(f'PostgreSQL account to change: {arguments.Account}')
        print(f'Odoo connects with: {odoo_account}' + (' (odoo.conf will be updated too)' if odoo_account == arguments.Account else ' (not affected)'))
        current = getpass.getpass('Current password: ')
        new = getpass.getpass('New password: ')
        if new != getpass.getpass('New password again: '):
            raise Refused('The two new passwords are different.')
        used_by_odoo, old_works = change(arguments.Config, arguments.Account, current, new)
    except (Refused, KeyboardInterrupt) as error:
        print(f'\nNOT CHANGED: {error}')
        return 1
    print('\nCHANGED. The new password works and Odoo can connect.')
    if old_works:
        print('WARNING: the old password still works too. PostgreSQL does not check passwords for this connection: read its pg_hba.conf file.')
    print('Start SBR213 again with Start.bat.' if used_by_odoo else 'SBR213 does not need a restart.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
