import asyncio
import contextvars
import copy
import html
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter, TelegramUnauthorizedError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (CallbackQuery, ChatPermissions, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto,
                           KeyboardButton, Message, ReplyKeyboardMarkup, WebAppInfo)

MSK = timezone(timedelta(hours=3))   # московское время

# База данных (SQLite) для 7 бота. Если db.py забыли загрузить, остальные боты всё равно работают.
try:
    import db
except Exception:  # noqa: BLE001
    db = None
    logging.getLogger(__name__).exception("db.py не найден или не импортируется: функции базы отключены")

# ===================== НАСТРОЙКИ =====================
# Здесь описаны все боты. Один файл запускает сразу всех ботов из списка,
# у каждого свой токен, свой канал и свои тексты.
BOT_LIST = [
    {
        "name": "RFX TM",
        "disabled": True,   # бот отключён: на любое обращение отвечает «Бот отключён», ничего не публикует
        "token": "8859568600:AAGUooc9aofLfVLABVhuO5f06vHLroaS-b8",
        # ID группы админов, куда приходят заявки (начинается с -100)
        "admin_chat": -1004471015730,
        # Канал для публикации. Бот должен быть админом с правом публикации.
        "channel": "@rfx_tm",
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": (
                "👥 Состав TMM\n\n"
                "👑 Владелец: @username\n"
                "🛡 Админы: @username, @username\n"
                "⚔️ Игроки: список в закрепе канала @rfx_tm"
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "Rfxnewbot",
        "disabled": True,   # бот отключён: на любое обращение отвечает «Бот отключён», ничего не публикует
        "token": "8604255988:AAGYBZnKvyDqxqE03ItdwOB7poNpQtKHBCw",
        # ID группы админов второго бота
        "admin_chat": -1004425687664,
        "channel": "@yefanew",
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав: впишите сюда текст",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "TRANSFER MARKET RFX",
        "token": "8834532336:AAG18QmPXVjSOrl-ttlfhhIdWLWsMG5knls",
        # ID группы админов третьего бота
        "admin_chat": -1004392746678,
        "channel": "@tmaaarfxoffical",
        # Все публикации в канале жирным шрифтом
        "bold": True,
        # Кнопки меню в две колонки
        "columns": 2,
        # Команды /варн, /-варн, /варны, /регадмин в группе админов
        "commands": True,
        # Статистика сообщений участников группы админов (слово «стата» в группе)
        "message_stats": True,
        # Дополнительные функции включены только у третьего бота.
        "new_features": True,
        # Позиция выбирается кнопками (в заявках из POS_KINDS), а не вписывается вручную
        "pos_buttons": True,
        # Платформа игрока (кнопки) в «Свободном агенте» и кнопка «🔥 Срочно» в предпросмотре
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # ID владельцев, которым можно пользоваться командами (узнать у @userinfobot).
        # Если список пустой, командами может пользоваться только создатель группы админов.
        "owners": [8789627398, 6152736485, 8705699939],
        # Только эти ID могут назначать и снимать админов канала (/регадмин, /разадмин).
        # Варнами по-прежнему управляют все owners. Если ключа нет, права как у owners.
        "admin_managers": [8789627398, 7888926593],
        # Свои шаблоны именно для этого бота (добавлено поле «Позиция»)
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав: впишите сюда текст",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "TM Classic Football",
        "token": "7764049965:AAF3ThbH91bB9l4rVmITj8ksT0dl70oe48o",
        "admin_chat": -1004309373674,   # ID группы админов
        "channel": "@tm_RFX",
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        # Какие кнопки и в каком порядке показывать именно у этого бота
        "order": ["free", "players", "tovy", "club", "create_club", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "menu_players_stats", "mirror", "admins", "support", "report"],
        # Всё как у «Обычного TM»: цветные кнопки, жирный текст постов, пошаговые заявки, агенты, статистика игроков
        "colored_buttons": True,
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": True,
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        # Выбор позиции и платформы кнопками в анкете свободного агента.
        "pos_buttons": True,
        "platform_buttons": True,
        # Функции третьего бота: команды в группе (варны, админки), статистика сообщений,
        # админ-панель /admin, чёрный список, баннер, «Срочно». Меню кнопок и оформление постов остаются свои.
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "urgent_button": True,
        "start_banner": "",
        # Добавьте сюда Telegram ID владельцев этого бота (узнать у @userinfobot)
        "owners": [6152736485],
        "admin_managers": [6152736485],
        # Если отправить боту в личку стикер, он ответит его file_id (нужен для настройки "sticker")
        "sticker_helper": True,
        "overrides": {
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"), ("Актив (0/10)", "act")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}\n🔥 Актив: {act}",
            },
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "hint": "📝 Напишите какие игроки, тренеры и т.д. вам нужны:",
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Размер стадиона", "size"), ("Время", "time"),
                           ("Приватный сервер (необязательно)", "opt_srv")],
                "post": "🆚 Поиск товы ! ⚡️\n\n🏟 Клуб: {club}\n📐 Размер стадиона: {size}\n🕐 Время: {time}{opt_srv}",
            },
            "club": {
                "title": "Переход официально 🖊️",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new")],
                "post": "🖊️ Переход официально ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
            "support": {
                "title": "Тех. поддержка 🛠️",
                "hint": "💬 Напишите подробнее о проблеме (вопросе), который вас интересует:",
                # file_id стикера, который бот отправит вместе с этим сообщением (пусто = без стикера)
                "sticker": "",
            },
        },
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
            # К каждому имени дописывайте « — @юзернейм»: тогда юзернейм подсветится и по нажатию откроется профиль
            "admins": (
                "👥 Наши админы\n\n"
                "👑 Владелец (по всем вопросам):\n"
                "Жетрин — @Fodgo_mm\n\n"
                "📋 Отвечают за заявки:\n"
                "Mike Maignan — @fuckquinn\n"
                "Alikhan — @lopufu\n"
                "Пакостность — @Idiot000\n"
                "Fako — @Fako_fut\n"
                "Bogdaninho — @Bogdaninho_official\n"
                "Онурко — @Onurka5\n"
                "Laknezz — @Durovosnova\n\n"
                "🏆 Отвечают за рейтинг топов и ЗМ:\n"
                "Danik — @ibvos\n"
                "Фасинов — @Fasinov"
            ),
        },
    },
    {
        "name": "TFTM 5vs5",
        "mystic": {"fake_id": 6152736485, "fake_name": "Майк (Магман)"},
        "token": "8988480346:AAGHdPz_rcaIJG5A4ZAh-Oioa0_VZPRpq9c",
        "admin_chat": -1004299373882,
        "channel": "@tmrfxofficial",
        # Все публикации в канале жирным шрифтом
        "bold": True,
        # Чтобы пользоваться ботом, нужно быть подписанным на все эти каналы.
        # Бот должен быть АДМИНОМ в каждом из них, иначе Telegram не даёт проверить подписку.
        "required_subs": [
            ("Канал", "@redmadridothcibarci"),
            ("Канал", "@rfxtmroblox"),
            ("Канал", "@mbappitorss"),
        ],
        # Все функции третьего бота
        "colored_buttons": True,
        "warn_limit": 9,
        # Реестр сборных: /newnation, /callup и т.д. (registry_autopost: True публиковать принятые вызовы в канал)
        "registry": True,
        "registry_autopost": False,
        # Переключатель режимов (в админ-панели): клубный футбол <-> чемпионат мира
        "modes": {
            "club": {"label": "⚽ Клубный футбол"},
            "wc": {
                "label": "🌍 Чемпионат мира",
                "start_text": "🌍 ЧЕМПИОНАТ МИРА ПО ФУТБОЛУ!\n\nСобирай сборную, ищи игроков и товарищеские матчи. Какое объявление опубликовать?",
                "order": ["free", "callup", "players", "tovy", "club", "menu_nations", "support", "report"],
                "overrides": {
                    "free": {
                        "title": "Хочу в сборную 🌍",
                        "fields": [("Ник", "nick"), ("Страна", "country"), ("Позиция", "pos"), ("Платформа", "plat"),
                                   ("Уровень (необязательно)", "opt_lvl")],
                        "post": "🌍 ЧМ | Хочу в сборную ! ⚡️\n\n⚔️ {nick}\n🏳️ Играет за: {country}\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}",
                    },
                    "players": {
                        "title": "Сборной нужны игроки 📞",
                        "fields": [("Сборная", "country"), ("Позиции", "pos"), ("Требования", "req")],
                        "post": "🌍 ЧМ | Сборной нужны игроки ! ⚡️\n\n🏳️ Сборная: {country}\n📍 Нужные позиции: {pos}\n\n‼️Требования:\n{req}",
                    },
                    "tovy": {
                        "title": "Товарищеский матч 🆚",
                        "fields": [("Сборная", "country"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                                   ("Требования", "req")],
                        "post": "🌍 ЧМ | Товарищеский матч ! ⚡️\n\n⚔️ Сборная: {country}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
                    },
                    "club": {
                        "title": "Переход в другую сборную 🔁",
                        "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Из сборной", "old"), ("В сборную", "new")],
                        "post": "🌍 ЧМ | Переход в другую сборную ! ⚡️\n\n⚔️ {nick}\n📍 Позиция: {pos}\n➡️ {old} → {new}",
                    },
                },
            },
        },
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Добавьте сюда Telegram ID владельцев этого бота (узнать у @userinfobot)
        "owners": [6152736485, 8013705246],
        "admin_managers": [6152736485, 8013705246],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав: впишите сюда текст",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "RSS TM",
        "token": "9277822983:AAEAtTOFuBJfAJRzbI-hndmDjUBaTuEz2FM",
        "admin_chat": -1005642889091,
        "channel": "@transfermarketn",
        # Все публикации в канале жирным шрифтом
        "bold": True,
        # Чтобы пользоваться ботом, нужно быть подписанным на все эти каналы.
        # Бот должен быть АДМИНОМ в каждом из них, иначе Telegram не даёт проверить подписку.
        "required_subs": [],
        # Все функции третьего бота
        "colored_buttons": True,
        "warn_limit": 9,
        # Реестр сборных: /newnation, /callup и т.д. (registry_autopost: True публиковать принятые вызовы в канал)
        "registry": True,
        "registry_autopost": False,
        # Переключатель режимов (в админ-панели): клубный футбол <-> чемпионат мира
        "modes": {
            "club": {"label": "⚽ Клубный футбол"},
            "wc": {
                "label": "🌍 Чемпионат мира",
                "start_text": "🌍 ЧЕМПИОНАТ МИРА ПО ФУТБОЛУ!\n\nСобирай сборную, ищи игроков и товарищеские матчи. Какое объявление опубликовать?",
                "order": ["free", "callup", "players", "tovy", "club", "menu_nations", "support", "report"],
                "overrides": {
                    "free": {
                        "title": "Хочу в сборную 🌍",
                        "fields": [("Ник", "nick"), ("Страна", "country"), ("Позиция", "pos"), ("Платформа", "plat"),
                                   ("Уровень (необязательно)", "opt_lvl")],
                        "post": "🌍 ЧМ | Хочу в сборную ! ⚡️\n\n⚔️ {nick}\n🏳️ Играет за: {country}\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}",
                    },
                    "players": {
                        "title": "Сборной нужны игроки 📞",
                        "fields": [("Сборная", "country"), ("Позиции", "pos"), ("Требования", "req")],
                        "post": "🌍 ЧМ | Сборной нужны игроки ! ⚡️\n\n🏳️ Сборная: {country}\n📍 Нужные позиции: {pos}\n\n‼️Требования:\n{req}",
                    },
                    "tovy": {
                        "title": "Товарищеский матч 🆚",
                        "fields": [("Сборная", "country"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                                   ("Требования", "req")],
                        "post": "🌍 ЧМ | Товарищеский матч ! ⚡️\n\n⚔️ Сборная: {country}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
                    },
                    "club": {
                        "title": "Переход в другую сборную 🔁",
                        "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Из сборной", "old"), ("В сборную", "new")],
                        "post": "🌍 ЧМ | Переход в другую сборную ! ⚡️\n\n⚔️ {nick}\n📍 Позиция: {pos}\n➡️ {old} → {new}",
                    },
                },
            },
        },
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Добавьте сюда Telegram ID владельцев этого бота (узнать у @userinfobot)
        "owners": [8384744799],
        "admin_managers": [8384744799],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав: впишите сюда текст",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "Rfxtmabotbot",
        "token": "9067530119:AAGw60uExTH4D_BLn59uA1SlEsc7isJngaE",
        "admin_chat": -1003952821597,
        "channel": "@rfxtmroblox",
        # Все функции третьего бота: жирный шрифт, две колонки, команды, статистика, панель и т.д.
        "bold": True,
        "columns": 2,
        # Меню как по умолчанию, плюс «Создание клуба»
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Добавьте сюда Telegram ID владельцев этого бота (узнать у @userinfobot)
        "owners": [6152736485, 5387490722, 8644783087],
        "admin_managers": [6152736485, 5387490722, 8644783087],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": (
                "👥 Состав TMM\n\n"
                "👑 Владелец: @username\n"
                "🛡 Админы: @username, @username\n"
                "⚔️ Игроки: список в закрепе канала @rfxtmroblox"
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "RM29 FUT TM",
        "token": "9075535074:AAGEQFJuplc4GcqyauOJML4u1ZhBQr_Vcpc",
        "admin_chat": -1004397304896,
        "channel": "@rm29fut",
        # Все функции третьего бота + цветные кнопки
        "bold": True,
        "colored_buttons": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Кнопки меню: заявки + разделы с текстом (Состав TMM, Наши админы, Зеркало), тексты правятся в /admin
        # Тех. поддержка: при принятии админ пишет пользователю, как решить проблему
        "support_reply": True,
        # Полное меню как у шестого бота
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        # «Наши админы» в /admin редактирует текст кнопки «Состав TMM» в меню бота
        "editable_info": ["admins"],
        "info_alias": {"admins": "tmm"},
        # Telegram ID владельцев бота
        "owners": [6152736485, 8664234160, 7756864354],
        "admin_managers": [6152736485, 8664234160, 7756864354],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав TMM\n\nСписок админов пока не заполнен. Его можно ввести в /admin → «Наши админы».",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "TMSF26 TM",
        "token": "9032963254:AAExS7T7lmNAiO98eaxCnBZHXOzuu3sxcC0",
        "admin_chat": -1003837693106,
        "channel": "@tmsf26",
        # Те же функции, что у RM29 FUT TM
        "bold": True,
        "colored_buttons": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        "league_guide": True,
        # Тех. поддержка: при принятии админ пишет пользователю, как решить проблему
        "support_reply": True,
        # Полное меню как у шестого бота
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        # «Наши админы» в /admin редактирует текст кнопки «Состав TMM» в меню бота
        "editable_info": ["admins"],
        "info_alias": {"admins": "tmm"},
        "owners": [6152736485, 8104186656],
        "admin_managers": [6152736485, 8104186656],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав TMM\n\nСписок админов пока не заполнен. Его можно ввести в /admin → «Наши админы».",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "SSUJ TM",
        "token": "9264929442:AAEPpsrPxp0dFwwHL81TKidPZPS0e80Fkx8",
        "admin_chat": -1004401983346,
        "channel": "@ssujendndnh",
        # Те же функции, что у TMSF26 TM
        "bold": True,
        "colored_buttons": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Тех. поддержка: при принятии админ пишет пользователю, как решить проблему
        "support_reply": True,
        # Полное меню как у шестого бота
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        # «Наши админы» в /admin редактирует текст кнопки «Состав TMM» в меню бота
        "editable_info": ["admins"],
        "info_alias": {"admins": "tmm"},
        "owners": [6152736485, 5934922610],
        "admin_managers": [6152736485, 5934922610],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав TMM\n\nСписок админов пока не заполнен. Его можно ввести в /admin → «Наши админы».",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "RFL TM",
        "token": "9243450652:AAGnp4DtEkXnNjvQkUcd2LG4D43aZBzswXU",
        "admin_chat": -1003789092052,
        "channel": "@tm_rfl",
        # Те же функции, что у SSUJ TM
        "bold": True,
        "colored_buttons": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Тех. поддержка: при принятии админ пишет пользователю, как решить проблему
        "support_reply": True,
        # Полное меню как у шестого бота
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        # «Наши админы» в /admin редактирует текст кнопки «Состав TMM» в меню бота
        "editable_info": ["admins"],
        "info_alias": {"admins": "tmm"},
        "owners": [7855576310],
        "admin_managers": [7855576310],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав TMM\n\nСписок админов пока не заполнен. Его можно ввести в /admin → «Наши админы».",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "APL TM",
        "token": "9012300397:AAGKLXEdykKERJxeEjGml_o4F2zS6MYf5jg",
        "admin_chat": -1003543119394,
        "channel": "@aplfut4",
        # Те же функции, что у SSUJ TM + лига (league)
        "bold": True,
        "colored_buttons": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Тех. поддержка: при принятии админ пишет пользователю, как решить проблему
        "support_reply": True,
        # Полное меню как у шестого бота
        "order": ["tovy", "return", "free", "club", "create_club", "pause", "end", "players",
                  "position", "nick", "tmm", "mirror", "support", "report"],
        # «Наши админы» в /admin редактирует текст кнопки «Состав TMM» в меню бота
        "editable_info": ["admins"],
        "info_alias": {"admins": "tmm"},
        "owners": [5934922610],
        "admin_managers": [5934922610],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав TMM\n\nСписок админов пока не заполнен. Его можно ввести в /admin → «Наши админы».",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "BloxStrike TM",
        "token": "9093649658:AAFMkCv93hU7rbNKVRJAtYprbCtPWoe1pOY",
        "admin_chat": -1004343461084,
        "channel": "@BloxStrikeTransferMarket",
        "bold": True,
        "columns": 2,
        "order": ["free", "club", "players", "tovy", "support", "report"],
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        # Роли в BloxStrike вместо футбольных позиций
        "positions": ["Снайпер", "Штурмовик", "Поддержка", "Капитан", "Универсал"],
        "pos_label": "роль",
        "pos_title": "Роль",
        "owners": [8931102223, 6152736485, 5387490722],
        "admin_managers": [8931102223, 6152736485, 5387490722],
        "overrides": {
            "free": {
                "title": "Ищу команду 👤",
                "fields": [("Ник", "nick"), ("Роль", "pos"), ("Платформа", "plat"),
                           ("Ранг (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤 Ищу команду ! ⚡️\n\n⚔️ {nick} - ищет команду\n🎯 Роль: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "club": {
                "title": "Официальные переходы 🖊️",
                "fields": [("Ник", "nick"), ("Роль", "pos"), ("Из команды", "old"), ("В команду", "new")],
                "post": "🖊️ Официальный переход ! ⚡️\n\n⚔️ {nick}\n🎯 Роль: {pos}\n➡️ {old} → {new}",
            },
            "players": {
                "title": "Ищу игроков 📞",
                "fields": [("Команда", "club"), ("Нужные роли", "pos"), ("Время (необязательно)", "opt_time"), ("Требования", "req")],
                "post": "📞 Ищу игроков в команду ! ⚡️\n\n🏆 Команда: {club}\n🎯 Нужные роли: {pos}{opt_time}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Команда", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Команда: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {},
    },
    {
        "name": "RFX CIS TM",
        "token": "9060245353:AAGCxwSHy_xEzNdrSfgt9BJPPRSr4v-MyKE",
        # Бот использует базу данных (db.py): игроки, клубы, сборные, ставки
        "use_db": True,
        # Меню как по умолчанию + кнопки профиля, статистики и ставок (работают через базу данных)
        "order": ["tovy", "return", "free", "club", "pause", "end", "players", "position", "nick",
                  "tmm", "mirror", "support", "report", "menu_profile", "menu_stats", "menu_bets"],
        "admin_chat": -1004363191219,
        "channel": "@rfxcistm",
        # Все функции третьего бота: жирный шрифт, две колонки, команды, статистика, панель и т.д.
        "bold": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "start_banner": "",
        "owners": [7905982654, 6152736485],
        "admin_managers": [7905982654, 6152736485],
        "overrides": {
            "free": {
                "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Платформа", "plat"),
                           ("Уровень (необязательно)", "opt_lvl"), ("Требования", "req")],
                "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n📍 Позиция: {pos}\n🎮 Платформа: {plat}{opt_lvl}\n\n‼️Требования:\n{req}",
            },
            "tovy": {
                "fields": [("Клуб", "club"), ("Время", "time"), ("Приватный сервер (необязательно)", "opt_srv"),
                           ("Требования", "req")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}{opt_srv}\n\n‼️Требования:\n{req}",
            },
        },
        "start_text": "Привет, какое объявление ты хочешь увидеть в канале?",
        "info": {
            "tmm": "👥 Состав: впишите сюда текст",
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала бота пишите @fuckquinn",
        },
    },
    {
        "name": "TM Brawl Stars",
        "colored_buttons": True,
        "token": "9196570063:AAE5HObmA24TGwHfi9ZYa_fKZBA8e6sLtZI",
        "admin_chat": -1004305221376,
        "channel": "@tmrssnn2",
        "new_features": True,
        "commands": True,
        "columns": 2,
        "bold": True,
        "message_stats": True,
        "urgent_button": True,
        "warn_managers": [8834733113],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["free", "players", "scrims", "club", "position", "nick", "pause", "return", "end", "support", "report"],
        "pos_buttons": True,
        "pos_label": "класс",
        "pos_title": "Класс бойца",
        "positions": ["Урон", "Танк", "Стрелок", "Артиллерия", "Контроль", "Убийца", "Поддержка", "Универсал"],
        "owners": [8834733113],
        "admin_managers": [8834733113],
        "overrides": {
            "players": {
                "title": "Поиск игроков в команду 📞",
                "fields": [("Команда", "team"), ("Нужный класс", "pos"), ("Ранг/трофеи", "rank"), ("Требования", "req")],
                "post": "📞 Поиск игроков ! ⚡️\n\n🏆 Команда: {team}\n🎯 Нужный класс: {pos}\n🏅 Ранг/трофеи: {rank}\n\n‼️Требования:\n{req}",
            },
            "club": {
                "title": "Переход в команду 🔁",
                "fields": [("Ник", "nick"), ("Класс", "pos"), ("Из команды", "old"), ("В команду", "new")],
                "post": "🔁 Переход в команду ! ⚡️\n\n⚔️ {nick}\n🎯 Класс: {pos}\n➡️ {old} → {new}",
            },
            "position": {
                "title": "Смена класса 🔄",
                "fields": [("Ник", "nick"), ("Старый класс", "old"), ("Новый класс", "new")],
                "post": "🔄 Смена класса ! ⚡️\n\n⚔️ {nick}\n🎯 {old} → {new}",
            },
            "nick": {
                "title": "Смена ника ✏️",
                "fields": [("Старый ник", "old"), ("Новый ник", "new"), ("Тег", "tag")],
                "post": "✏️ Смена ника ! ⚡️\n\n⚔️ {old} → {new}\n🏷 Тег: {tag}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Команда", "team"), ("Причина", "reason"), ("Срок", "term")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n🏆 Команда: {team}\n📝 Причина: {reason}\n⏳ Срок: {term}",
            },
            "return": {
                "title": "Возвращение карьеры ⬅️",
                "fields": [("Ник", "nick"), ("Класс", "pos"), ("Прошлая команда", "team")],
                "post": "⬅️ Возвращение карьеры ! ⚡️\n\n⚔️ {nick} возвращается\n🎯 Класс: {pos}\n🏆 Прошлая команда: {team}",
            },
            "end": {
                "title": "Завершение карьеры ⚰️",
                "fields": [("Ник", "nick"), ("Команда", "team"), ("Причина", "reason")],
                "post": "⚰️ Завершение карьеры ! ⚡️\n\n⚔️ {nick}\n🏆 Команда: {team}\n📝 Причина: {reason}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [
                    ("Ник", "nick"),
                    ("Тег", "tag"),
                    ("Класс", "pos"),
                    ("Ранг", "rank"),
                    ("Любимые бойцы", "brawlers"),
                    ("Опыт", "experience"),
                ],
                "post": (
                    "👤 Свободный агент Brawl Stars ! ⚡️\n\n"
                    "⚔️ Ник: {nick}\n"
                    "🏷 Тег: {tag}\n"
                    "🎯 Класс бойца: {pos}\n"
                    "🏆 Ранг: {rank}\n"
                    "💥 Любимые бойцы: {brawlers}\n"
                    "⌛ Опыт: {experience}"
                ),
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь увидеть в канале?",
        "info": {},
    },
    {
        "name": "TM Brawl Stars 2",
        "colored_buttons": True,
        "token": "9138812388:AAFBE-DRFt1PdU64UWCFBZ2RV5-uli__K_A",
        "admin_chat": -1005981562730,
        "channel": "@tmbrawls",
        "new_features": True,
        "commands": True,
        "columns": 2,
        "bold": True,
        "message_stats": True,
        "urgent_button": True,
        "warn_managers": [6011713058],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["free", "players", "scrims", "club", "position", "nick", "pause", "return", "end", "support", "report"],
        "pos_buttons": True,
        "pos_label": "класс",
        "pos_title": "Класс бойца",
        "positions": ["Урон", "Танк", "Стрелок", "Артиллерия", "Контроль", "Убийца", "Поддержка", "Универсал"],
        "owners": [6011713058],
        "admin_managers": [6011713058],
        "overrides": {
            "players": {
                "title": "Поиск игроков в команду 📞",
                "fields": [("Команда", "team"), ("Нужный класс", "pos"), ("Ранг/трофеи", "rank"), ("Требования", "req")],
                "post": "📞 Поиск игроков ! ⚡️\n\n🏆 Команда: {team}\n🎯 Нужный класс: {pos}\n🏅 Ранг/трофеи: {rank}\n\n‼️Требования:\n{req}",
            },
            "club": {
                "title": "Переход в команду 🔁",
                "fields": [("Ник", "nick"), ("Класс", "pos"), ("Из команды", "old"), ("В команду", "new")],
                "post": "🔁 Переход в команду ! ⚡️\n\n⚔️ {nick}\n🎯 Класс: {pos}\n➡️ {old} → {new}",
            },
            "position": {
                "title": "Смена класса 🔄",
                "fields": [("Ник", "nick"), ("Старый класс", "old"), ("Новый класс", "new")],
                "post": "🔄 Смена класса ! ⚡️\n\n⚔️ {nick}\n🎯 {old} → {new}",
            },
            "nick": {
                "title": "Смена ника ✏️",
                "fields": [("Старый ник", "old"), ("Новый ник", "new"), ("Тег", "tag")],
                "post": "✏️ Смена ника ! ⚡️\n\n⚔️ {old} → {new}\n🏷 Тег: {tag}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Команда", "team"), ("Причина", "reason"), ("Срок", "term")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n🏆 Команда: {team}\n📝 Причина: {reason}\n⏳ Срок: {term}",
            },
            "return": {
                "title": "Возвращение карьеры ⬅️",
                "fields": [("Ник", "nick"), ("Класс", "pos"), ("Прошлая команда", "team")],
                "post": "⬅️ Возвращение карьеры ! ⚡️\n\n⚔️ {nick} возвращается\n🎯 Класс: {pos}\n🏆 Прошлая команда: {team}",
            },
            "end": {
                "title": "Завершение карьеры ⚰️",
                "fields": [("Ник", "nick"), ("Команда", "team"), ("Причина", "reason")],
                "post": "⚰️ Завершение карьеры ! ⚡️\n\n⚔️ {nick}\n🏆 Команда: {team}\n📝 Причина: {reason}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [
                    ("Ник", "nick"),
                    ("Тег", "tag"),
                    ("Класс", "pos"),
                    ("Ранг", "rank"),
                    ("Любимые бойцы", "brawlers"),
                    ("Опыт", "experience"),
                ],
                "post": (
                    "👤 Свободный агент Brawl Stars ! ⚡️\n\n"
                    "⚔️ Ник: {nick}\n"
                    "🏷 Тег: {tag}\n"
                    "🎯 Класс бойца: {pos}\n"
                    "🏆 Ранг: {rank}\n"
                    "💥 Любимые бойцы: {brawlers}\n"
                    "⌛ Опыт: {experience}"
                ),
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь увидеть в канале?",
        "info": {},
    },
    {
        "name": "Обычный TM",
        "colored_buttons": True,
        "token": "9196525702:AAH3OCxrBhSqDKen_-5CN8gNyVf_WCPkekA",
        "admin_chat": -1003901105095,
        "channel": "@transfermarketfut",
        "always_open": True,   # принимает заявки круглосуточно (снять: /hours 7 0)
        "daily_best": True,    # в 00:00 в канал — лучший админ дня (без «приём закрыт»)
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": True,
        # Mini App: адрес страницы на GitHub Pages (https). Пусто — кнопки приложения не будет.
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6463544523, 8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "admin_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "warn_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "menu_players_stats", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # Полная копия «Обычного TM» (все заявки, агенты, правила, Mini App), но без статистики игроков
        "name": "TMRFX",
        "colored_buttons": True,
        "token": "9195825111:AAG3Sqqj0VZHiMv7xAisuEf3gDvny_bU_FA",
        "admin_chat": -1005646623364,
        "channel": "@tmarfx",
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": False,   # статистика игроков не подключена
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6463544523, 8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "admin_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "warn_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # Ещё одна полная копия «Обычного TM» (все заявки, агенты, правила, Mini App), без статистики игроков
        "name": "TMRF",
        "colored_buttons": True,
        "token": "9108129427:AAEIhBREL9WHg3kpZFz6eUKNiJc-CEhNjPE",
        "admin_chat": -1005706549426,
        "channel": "@tm_RFX",
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": False,   # статистика игроков не подключена
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6463544523, 8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "admin_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "warn_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "position", "nick", "pause", "return", "end", "tmm", "agents", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # Полная копия «Обычного TM» (все заявки, агенты, правила, Mini App и статистика игроков)
        "name": "ArchivoVar",
        "colored_buttons": True,
        "token": "9032057304:AAHhgtC1pC3ONMW2u7ewQi8vUFvmmqARcK8",
        "admin_chat": -1005604104327,
        "channel": "@archivovarfut",
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": True,
        "player_stats_file": "tm_player_stats_archivo.json",   # своя статистика, с «Обычным TM» не смешивается
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6463544523, 8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "admin_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "warn_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "menu_players_stats", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # Полная копия «Обычного TM» (все заявки, агенты, правила, Mini App и статистика игроков)
        "name": "TransMarkt",
        "colored_buttons": True,
        "token": "9197213203:AAFtIQRSugzvkVAD65n_AKsCfTPS0du4s_8",
        "admin_chat": -1005680607265,
        "channel": "@TransMarktRFX",
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": True,
        "player_stats_file": "tm_player_stats_transmarkt.json",   # своя статистика, с «Обычным TM» не смешивается
        "webapp_url": "https://28vph798wb-web.github.io/transfer-market-app/",
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6463544523, 8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "admin_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "warn_managers": [8646925814, 6542310914, 2090818435, 5934922610, 6521440750, 6651513338, 8931102223, 1812747445, 6896347460, 8457241398, 8664234160, 6152736485, 8705699939, 7346829772, 5207490705],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "menu_players_stats", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
        },
        "start_text": "Привет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ТММ\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        "name": "HLTV ACL",
        "token": "9264078235:AAH2HTZUdgW7eUh3zCL61Y4i7Yk5weFCuGc",
        # Заявки приходят владельцу в ЛИЧКУ бота (не в группу)
        "admin_chat": 8048906498,
        "channel": "@AclHLTV",
        "columns": 1,
        "order": ["hltv_me", "hltv_find", "hltv_top", "transfer", "profile", "menu_admin"],
        # Предпросмотр, админ-панель, чёрный список, кнопки правки под заявкой
        "new_features": True,
        "hltv": True,
        # Анкеты принимаются круглосуточно и без @username
        "always_open": True,
        "no_username": True,
        "no_username_kinds": ["transfer", "profile"],
        # В уведомлении игроку не пишем, кто принял заявку
        "show_admin": False,
        # В админ-панели оставляем только то, что нужно HLTV
        "hide_panel": ["panel_close", "panel_open", "panel_edit:admins", "panel_banner",
                       "panel_warn", "panel_sng", "panel_sponsors"],
        "owners": [8048906498],
        "admin_managers": [8048906498],
        "overrides": {
            "transfer": {
                "title": "Продажа игрока 🔄",
                "fields": [("Ник игрока", "nick"), ("Сумма трансфера", "sum"),
                           ("Текущая команда", "old"), ("Новая команда", "new")],
                "post": "TRANSFER NEWS\n\n🔄 ТРАНСФЕР ИГРОКА!\n\n"
                        "Игрок {nick} покидает команду {old} и переходит в {new}.\n\n"
                        "💰 Сумма трансфера: {sum}\n\n"
                        "📢 Следите за трансферами вместе с HLTV ACL!",
            },
            "profile": {
                "title": "HLTV анкета 🧾",
                "fields": [("Ник", "nick"), ("Команда", "team"), ("Трофеи", "trophies"), ("Амплуа", "role")],
                "post": "HLTV PLAYER PROFILE\n\nPLAYER PROFILE\n\n"
                        "Nickname: {nick}\nTeam: {team}\nTrophies: {trophies}\nRole: {role}\n\n"
                        "OFFICIAL HLTV ACL PLAYER DATABASE",
            },
        },
        # Вопрос про фото после анкеты (в профиле оно необязательное)
        "media_prompt": "📷 Пришлите фотографию игрока к заявке (необязательно).\n"
                        "Если фото не нужно, нажмите «Пропустить».",
        "start_text": (
            "Добро пожаловать в официальный бот HLTV ACL!\n\n"
            "Выберите нужный раздел:\n\n"
            "🔄 Продажа игрока — создать новость о трансфере игрока.\n"
            "🧾 HLTV анкета — создать профиль игрока.\n"
            "👤 Мой профиль — регистрация, ник, статистика, карьера и достижения.\n"
            "🔎 Найти игрока и 🏆 Топ игроков — смотри профили других.\n"
            "🛠 Админ-панель — проверка, редактирование и публикация анкет."
        ),
        "info": {},
    },
    {
        # ===================== STANDOFF 2 TM =====================
        # Заготовка бота для Standoff 2: те же заявки, админы, канал и модерация, что и у остальных.
        # Нужно вставить реальный токен из @BotFather (в нём ID бота), свой канал и группу админов.
        "name": "Standoff 2 TM",
        "token": "8625406202:AAF59DJZyu_b5oANmF4f4FGT0qvjdit21GY",
        "admin_chat": -1004499808141,                                # группа админов Standoff 2
        "channel": "@transfermarket_fut",                             # канал публикации (бот админ)
        "columns": 2,
        "step_by_step": True,
        "new_features": True,
        "agents": True,
        # Статистику игроков (голы/ассисты) для Standoff 2 пока не ведём: включите True, когда определимся с полями
        "player_stats": False,
        # Статистика Standoff 2: результаты матчей (5×5, 2×2, 1×1, соревы, союзники) и база игроков
        "so2_stats": True,
        "urgent_button": True,
        "start_text": "Привет! Какое объявление по Standoff 2 ты хочешь опубликовать?",
        # Кнопки в меню (порядок важен): свободный агент, клуб ищет игроков, скрим, переход, пауза, конец, правила, статистика
        "order": ["free", "players", "tovy", "club", "pause", "end", "contracts", "so2:mmr::0", "agents", "mirror", "support", "report"],
        "overrides": {
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Ранг", "rank"), ("Роль (Ствол/Снайпер/Штурм/Саппорт)", "role"),
                           ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick}\n🏅 Ранг: {rank}\n🎯 Роль: {role}\n\n‼️ Требования:\n{req}",
            },
            "players": {
                "title": "Клуб ищет игроков 📞",
                "fields": [("Клуб", "club"), ("Нужные роли", "roles"), ("Ранг", "rank"),
                           ("Требования", "req")],
                "post": "📞 Клуб ищет игроков ! ⚡️\n\n🏟 Клуб: {club}\n🎯 Нужные роли: {roles}\n🏅 Ранг: {rank}\n\n‼️ Требования:\n{req}",
            },
            "tovy": {
                "title": "Поиск скрима 🆚",
                "fields": [("Клуб", "club"), ("Формат (5×5, 2×2)", "format"), ("Время", "time"),
                           ("Требования", "req")],
                "post": "🆚 Поиск скрима ! ⚡️\n\n🏟 Клуб: {club}\n📐 Формат: {format}\n🕐 Время: {time}\n\n‼️ Требования:\n{req}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Позиция в команде", "role"), ("Из клуба", "old"),
                           ("В клуб", "new"), ("Причина", "reason")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ {nick}\n🎯 Позиция: {role}\n➡️ {old} → {new}\n📝 Причина: {reason}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Клуб", "club"), ("Причина", "reason"), ("Срок", "term")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n📝 Причина: {reason}\n⏳ Срок: {term}",
            },
            "end": {
                "title": "Завершение карьеры ⚰️",
                "fields": [("Ник", "nick"), ("Клуб", "club"), ("Роль", "role"), ("Причина", "reason")],
                "post": "⚰️ Завершение карьеры ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n🎯 Роль: {role}\n📝 Причина: {reason}",
            },
        },
        "info": {
            "tmm": "👥 Состав TMM\n\nПо вопросам состава обращайтесь к администрации.",
            "contracts": (
                "📜 Правила клубов и переходов (Standoff 2)\n\n"
                "1. Переход в клуб согласуется игроком и принимающим клубом.\n"
                "2. После перехода игрок играет в составе клуба: 5×5 или 2×2.\n"
                "3. Пауза карьеры указывается с причиной и сроком.\n"
                "4. Завершение карьеры — только по причине; вернуться можно новой заявкой.\n"
                "5. Скримы согласуются клубами: формат, время и требования указываются заранее."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # ===================== ТРАНСФЕРНОЕ ОКНО RFX =====================
        # Отдельный бот: регистрация игрока (ник, позиция), кабинет, предложения клубов,
        # трансферное окно, вход владельца клуба по ключу, баланс клуба и аренда.
        "name": "Трансферное окно RFX",
        "token": "9020109786:AAGbgySDlzZYtXRuPilaTJ6WAy8O9wdgrfc",
        "columns": 1,
        "always_open": True,     # без расписания и без канала — всё в личке
        "tw": True,
        "owners": [6152736485],
        "admin_managers": [6152736485],
        "start_text": "👋 Трансферное окно RFX\n\nВыбери раздел в меню ниже.",
        "order": ["tw_cabinet", "tw_offers", "tw_window", "tw_my", "tw_club", "tw_admin"],
        "info": {},
    },
    {
        # ===================== NOX BOXING TM =====================
        # Трансферный рынок для игры NOX BOXING: клубы, свободные бойцы, вызовы на бой,
        # переходы, трансферы, пауза и конец карьеры, промоутеры, правила лиги.
        "name": "NOX BOXING TM",
        "colored_buttons": True,
        "token": "9014828637:AAHz1tFhvrwL8dTIxJVZDPSgvp9T9hTQstk",
        "admin_chat": -1005719956592,
        "channel": "@NOXBOXTM",
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "always_open": True,
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "urgent_button": True,
        "start_text": "🥊 NOX BOXING TM\n\nКакое объявление опубликовать? Свободный боец, клуб ищет бойца, вызов на бой, переход, трансфер, пауза или конец карьеры.",
        "order": ["free", "players", "tovy", "club", "transfer", "sell", "pause", "end", "contracts", "agents", "mirror", "support", "report"],
        "overrides": {
            "free": {
                "title": "Свободный боец 🥊",
                "fields": [("Ник", "nick"), ("Весовая категория", "weight"), ("Рекорд (В-П-КО)", "record"),
                           ("Требования", "req")],
                "post": "🥊 Свободный боец ! ⚡️\n\n⚔️ {nick}\n⚖️ Категория: {weight}\n📊 Рекорд: {record}\n\n‼️ Требования:\n{req}",
            },
            "players": {
                "title": "Клуб ищет бойца 📞",
                "fields": [("Клуб", "club"), ("Весовая категория", "weight"), ("Требования", "req")],
                "post": "📞 Клуб ищет бойца ! ⚡️\n\n🏟 Клуб: {club}\n⚖️ Категория: {weight}\n\n‼️ Требования:\n{req}",
            },
            "tovy": {
                "title": "Вызов на бой 🥊",
                "fields": [("Клуб", "club"), ("Соперник (клуб или боец)", "rival"), ("Весовая категория", "weight"),
                           ("Время", "time"), ("Ставка", "stake"), ("Требования", "req")],
                "post": "🥊 Вызов на бой ! ⚡️\n\n🏟 Клуб: {club}\n🆚 Соперник: {rival}\n⚖️ Категория: {weight}\n"
                        "🕐 Время: {time}\n💰 Ставка: {stake}\n\n‼️ Требования:\n{req}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник бойца", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"),
                           ("Причина", "reason")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Боец: {nick}\n➡️ {old} → {new}\n📝 Причина: {reason}",
            },
            "transfer": {
                "title": "Трансфер бойца 🔄",
                "fields": [("Ник бойца", "nick"), ("Из клуба", "old"), ("В клуб", "new"), ("Сумма", "sum"),
                           ("Условия", "terms")],
                "post": "🔄 Трансфер бойца ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Сумма: {sum}\n📝 Условия: {terms}",
            },
            "sell": {
                "title": "Выставить бойца на трансфер 📤",
                "fields": [("Ник бойца", "nick"), ("Клуб", "club"), ("Весовая категория", "weight"),
                           ("Цена (необязательно)", "opt_price")],
                "post": "📤 Боец выставлен на трансфер ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n⚖️ Категория: {weight}{opt_price}",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason"), ("Срок", "term")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}\n⏳ Срок: {term}",
            },
            "end": {
                "title": "Завершение карьеры ⚰️",
                "fields": [("Ник", "nick"), ("Клуб", "club"), ("Весовая категория", "weight"), ("Причина", "reason")],
                "post": "⚰️ Завершение карьеры ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n⚖️ Категория: {weight}\n📝 Причина: {reason}",
            },
        },
        "info": {
            "contracts": (
                "📜 Правила NOX BOXING\n\n"
                "1. Боец может состоять только в одном клубе.\n"
                "2. Весовая категория (наилегчайшая, лёгкая, полусредняя, средняя, полутяжёлая, тяжёлая) указывается в каждой заявке.\n"
                "3. Переход в клуб согласуется бойцом и клубом; трансфер оформляется по цене и условиям клуба.\n"
                "4. Вызов на бой: клуб указывает соперника, категорию, время и ставку. Бой идёт в одной категории.\n"
                "5. Пауза карьеры — с причиной и сроком; вернуться можно новой заявкой.\n"
                "6. Завершение карьеры — только по причине; вернуться можно новым бойцом.\n"
                "7. Промоутеры (агенты) помогают бойцам с переходами и трансферами."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации.",
        },
    },
    {
        # ===================== ФГЛ ЛИГА =====================
        # Бот лиги ФГЛ в стиле TM: заявки игроков и клубов (поиск игроков, товы, переходы,
        # трансферы, выставление на трансфер, свободные агенты, пауза/возвращение/конец карьеры),
        # агенты, правила контрактов, поддержка и жалобы, статистика игроков лиги.
        "name": "ФГЛ Лига",
        "colored_buttons": True,
        "token": "9284185715:AAG0_rryKpFrY-vocghTu1lQSr39-mewEe8",
        # Пока группа админов не задана — заявки приходят владельцу в личку.
        # В группе лиги: /setchat (куда присылать заявки), в канале: /setchannel @канал (куда публиковать).
        "admin_chat": 6152736485,
        "channel": "",
        "always_open": True,   # принимает заявки круглосуточно
        "bold": True,
        "step_by_step": True,
        "agents": True,
        "player_stats": True,
        "player_stats_file": "tm_player_stats_fgl.json",   # своя статистика, с другими ботами не смешивается
        "columns": 2,
        "commands": True,
        "message_stats": True,
        "new_features": True,
        "pos_buttons": True,
        "platform_buttons": True,
        "urgent_button": True,
        "owners": [6152736485],
        "admin_managers": [6152736485],
        "warn_managers": [6152736485],
        "hide_panel": ["panel_close", "panel_open", "panel_warn", "panel_sng"],
        "no_username_kinds": ["club", "position", "nick", "pause", "return", "end"],
        "order": ["players", "tovy", "club", "free", "transfer", "sell", "agent_search", "position", "nick", "pause", "return", "end", "tmm", "contracts", "agents", "menu_players_stats", "mirror", "support", "report"],
        "overrides": {
            "players": {
                "title": "Поиск игроков 📞",
                "fields": None,
                "post": "📞 Поиск игроков ! ⚡️\n\n{text}",
                "hint": "Напишите одним сообщением, какие игроки нужны в клуб и какие требования к ним:",
            },
            "tovy": {
                "title": "Поиск товы 🆚",
                "fields": [("Клуб", "club"), ("Стадион", "stadium"), ("Время", "time"), ("ВИП: наш или ваш", "vip")],
                "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🏟 Стадион: {stadium}\n🕐 Время: {time}\n👑 ВИП: {vip}",
            },
            "club": {
                "title": "Переход в клуб 🔁",
                "fields": [("Ник", "nick"), ("Из какого клуба", "old"), ("В какой клуб", "new"), ("PS (необязательно)", "ps")],
                "post": "🔁 Переход в клуб ! ⚡️\n\n⚔️ Игрок: {nick}\n➡️ {old} → {new}{ps}",
            },
            "free": {
                "title": "Свободный агент 👤",
                "fields": [("Ник", "nick"), ("Требования", "req")],
                "post": "👤 Свободный агент ! ⚡️\n\n⚔️ {nick} ищет клуб\n\n‼️ Требования:\n{req}",
            },
            "transfer": {
                "title": "Трансфер игрока 🔄",
                "fields": [("Ник", "nick"), ("Из клуба", "old"), ("В клуб", "new"),
                           ("Зарплата (за игровой месяц)", "salary"), ("Контракт (1, 2 или 3 сезона)", "seasons")],
                "post": "🔄 Трансфер игрока ! ⚡️\n\n⚔️ {nick}\n➡️ {old} → {new}\n💰 Зарплата: {salary} в месяц\n📅 Контракт: {seasons} сез.",
            },
            "pause": {
                "title": "Пауза карьеры ⏸️",
                "fields": [("Ник", "nick"), ("Причина", "reason")],
                "post": "⏸️ Пауза карьеры ! ⚡️\n\n⚔️ {nick}\n📝 Причина: {reason}",
            },
        },
        "start_text": "⚽ ФГЛ Лига\n\nПривет! Какое объявление ты хочешь опубликовать?",
        "info": {
            "tmm": "👥 Состав ФГЛ\n\nПо вопросам состава лиги обращайтесь к администрации.",
            "contracts": (
                "📜 Правила контрактов ФГЛ\n\n"
                "1. При подписании контракта клуб обязан указать зарплату футболиста.\n"
                "2. Зарплата выплачивается один раз за игровой месяц.\n"
                "3. Размер зарплаты устанавливается в ходе переговоров между игроком и клубом.\n"
                "4. Контракт заключается на 1, 2 или 3 сезона.\n"
                "5. После окончания контракта клуб обязан предложить игроку новый договор, если хочет его сохранить.\n"
                "6. Если клуб не выплачивает зарплату, игрок вправе расторгнуть контракт.\n"
                "7. При досрочном расторжении стороны договариваются о компенсации.\n"
                "8. Повысить зарплату посреди контракта игрок может только через переговоры."
            ),
            "mirror": "🪞 Зеркало бота\n\nПо вопросам зеркала пишите администрации лиги.",
        },
    }
]

# Названия информационных кнопок (общие для всех ботов)
INFO_TITLES = {
    "tmm": "Состав TMM 👥",
    "mirror": "Зеркало 🪞",
    "contracts": "Правила контрактов 📜",
    "agents": "Агенты 📇",
    "tma": "Список ТМА 📋",
    "admins": "Наши админы 👥",
}

# Заявки. Для каждой: название, поля (что заполняет пользователь), оформление поста.
# В оформлении {ключ} подставляется из полей. Юзернейм добавляется автоматически.
# post=None значит заявка идёт только админам и в канал не публикуется.
REQUESTS = {
    "tovy": {
        "title": "Поиск товы 🆚",
        "fields": [("Клуб", "club"), ("Время", "time"), ("Требования", "req")],
        "post": "🆚 Поиск товы ! ⚡️\n\n⚔️ Клуб: {club}\n🕐 Время: {time}\n\n‼️Требования:\n{req}",
    },
    "return": {
        "title": "Возвращение карьеры ⬅️",
        "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Прошлый клуб", "club")],
        "post": "⬅️ Возвращение карьеры ! ⚡️\n\n⚔️ {nick} возвращается\n📍 Позиция: {pos}\n🏟 Прошлый клуб: {club}",
    },
    "free": {
        "title": "Свободный агент ™",
        "fields": [("Ник", "nick"), ("Требования", "req")],
        "post": "👤Свободный агент ! ⚡️\n\n⚔️ {nick} - ищет клуб\n\n‼️Требования:\n{req}",
    },
    "agent_search": {
        "title": "Ищу агента 🤝",
        "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Клуб", "club"), ("Чего ждёте от агента", "want")],
        "post": "🤝 Ищу агента ! ⚡️\n\n⚔️ {nick}\n📍 Позиция: {pos}\n🏟 Клуб: {club}\n🎯 Ждёт от агента: {want}",
    },
    "club": {
        "title": "Переход в клуб 🖊️",
        "fields": [("Ник", "nick"), ("Позиция", "pos"), ("Из клуба", "old"), ("В клуб", "new")],
        "post": "🖊️ Переход в клуб ! ⚡️\n\n⚔️ {nick}\n📍 Позиция: {pos}\n➡️ {old} → {new}",
    },
    "create_club": {
        "title": "Создание клуба 🏟",
        "fields": [("Название клуба", "name"), ("Владелец (ник)", "owner"), ("Описание", "desc"), ("Требования к игрокам", "req")],
        "post": "🏟 Создание клуба ! ⚡️\n\n🏆 Клуб: {name}\n👑 Владелец: {owner}\n📝 Описание: {desc}\n\n‼️Требования:\n{req}",
    },
    "pause": {
        "title": "Приостановление карьеры ⏸️",
        "fields": [("Ник", "nick"), ("Клуб", "club"), ("Причина", "reason"), ("Срок", "term")],
        "post": "⏸️ Приостановление карьеры ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n📝 Причина: {reason}\n⏳ Срок: {term}",
    },
    "end": {
        "title": "Завершение карьеры ⚰️",
        "fields": [("Ник", "nick"), ("Клуб", "club"), ("Позиция", "pos"), ("Причина", "reason")],
        "post": "⚰️ Завершение карьеры ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n📍 Позиция: {pos}\n📝 Причина: {reason}",
    },
    "players": {
        "title": "Поиск игроков 📞",
        "fields": [("Клуб", "club"), ("Позиции", "pos"), ("Требования", "req")],
        "post": "📞 Поиск игроков ! ⚡️\n\n🏟 Клуб: {club}\n📍 Нужные позиции: {pos}\n\n‼️Требования:\n{req}",
    },
    "position": {
        "title": "Смена Позиции 🔄",
        "fields": [("Ник", "nick"), ("Старая позиция", "old"), ("Новая позиция", "new")],
        "post": "🔄 Смена позиции ! ⚡️\n\n⚔️ {nick}\n📍 {old} → {new}",
    },
    "nick": {
        "title": "Смена Никнейма ✏️",
        "fields": [("Старый ник", "old"), ("Новый ник", "new")],
        "post": "✏️ Смена никнейма ! ⚡️\n\n⚔️ {old} → {new}",
    },
    "callup": {
        "title": "Вызов в сборную 📣",
        "fields": [("Ник игрока", "nick"), ("Сборная", "country"), ("Позиция", "pos"),
                   ("Время сбора", "time"), ("Требования", "req")],
        "post": "🌍 ЧМ | Вызов в сборную ! 📣\n\n⚔️ Игрок: {nick}\n🏳️ Сборная: {country}\n📍 Позиция: {pos}\n🕐 Сбор: {time}\n\n‼️Требования:\n{req}",
    },
    "support": {"title": "Тех. поддержка 🛠️", "fields": None, "post": None,
                "hint": "Опишите проблему одним сообщением:"},
    "report": {"title": "Жалоба ⚠️", "fields": None, "post": None,
               "hint": "Опишите жалобу одним сообщением (на кого и что случилось):"},
    "scrims": {
        "title": "Поиск скрима 🎮",
        "fields": [("Команда", "team"), ("Время", "time"), ("Формат", "format"), ("Требования", "req")],
        "post": "🎮 Поиск скрима ! ⚡️\n\n🏆 Команда: {team}\n🕐 Время: {time}\n⚔️ Формат: {format}\n\n‼️Требования:\n{req}",
    },
    # Выставить игрока на трансфер: клуб не пишет в TM сам, заявку публикует бот
    "sell": {
        "title": "Выставить на трансфер 📤",
        "fields": [("Ник игрока", "nick"), ("Клуб", "club"), ("Позиция", "pos"),
                   ("Цена (необязательно)", "opt_price")],
        "post": "📤 Выставлен на трансфер ! ⚡️\n\n⚔️ {nick}\n🏟 Клуб: {club}\n📍 Позиция: {pos}{opt_price}",
    },
    # HLTV ACL (бот с флагом "hltv"): новость о трансфере и анкета игрока
    "transfer": {
        "title": "Продажа игрока 🔄",
        "fields": [("Ник игрока", "nick"), ("Сумма трансфера", "sum"),
                   ("Текущая команда", "old"), ("Новая команда", "new")],
        "post": "TRANSFER NEWS\n\n🔄 ТРАНСФЕР ИГРОКА!\n\n"
                "Игрок {nick} покидает команду {old} и переходит в {new}.\n\n"
                "💰 Сумма трансфера: {sum}\n\n"
                "📢 Следите за трансферами вместе с HLTV ACL!",
    },
    "profile": {
        "title": "HLTV анкета 🧾",
        "fields": [("Ник", "nick"), ("Команда", "team"), ("Трофеи", "trophies"), ("Амплуа", "role")],
        "post": "HLTV PLAYER PROFILE\n\nPLAYER PROFILE\n\n"
                "Nickname: {nick}\nTeam: {team}\nTrophies: {trophies}\nRole: {role}\n\n"
                "OFFICIAL HLTV ACL PLAYER DATABASE",
    },
}

# Порядок кнопок в меню
ORDER = [
    "tovy", "return", "free", "club", "pause", "end", "players",
    "position", "nick", "tmm", "mirror", "support", "report",
]
# ======================================================

# Настройки по ID бота (ID берётся из начала токена)
SUPER_ADMIN = 6152736485  # главный владелец: полный доступ во всех ботах
for _c in BOT_LIST:
    for _k in ("owners", "admin_managers", "warn_managers"):
        _lst = _c.setdefault(_k, [])
        if SUPER_ADMIN not in _lst:
            _lst.append(SUPER_ADMIN)
ORDINARY_TM_ID = 9196525702      # «Обычный TM» — с него делаются копии командой /newbot
CREATED_FILE = "/data/created_bots.json" if os.path.isdir("/data") else "created_bots.json"
try:
    with open(CREATED_FILE, encoding="utf-8") as _f:
        CREATED_BOTS = json.load(_f)   # копии, созданные владельцем командами в боте
except Exception:
    CREATED_BOTS = []
if not isinstance(CREATED_BOTS, list):
    CREATED_BOTS = []
for _c in CREATED_BOTS:
    if isinstance(_c, dict) and ":" in str(_c.get("token", "")):
        for _k in ("owners", "admin_managers", "warn_managers"):
            _lst = _c.setdefault(_k, [])
            if SUPER_ADMIN not in _lst:
                _lst.append(SUPER_ADMIN)
        BOT_LIST.append(_c)
CONFIGS = {int(c["token"].split(":")[0]): c for c in BOT_LIST if ":" in c["token"]}


# ---------- Статистика игроков лиги ----------
# Бота добавляют админом в канал и/или группу лиги — дальше он всё читает сам.
# Состав: строки «Гк Эдерсон», «Цз mr penis», «Нап неймар»… и название команды
# (строка «состав Команда» или первая строка без позиции) — в канале или в группе.
# Голы/ассисты/сейвы из сообщений (итог или по ходу матча) разбирает ИИ; бот сверяет ники
# с составами и сумму голов со счётом. Итог игрока = база (/playersimport) + проверенные матчи.
# Правка поста с результатом пересчитывает матч.
TM_STATS_FILE = "/data/tm_player_stats.json" if os.path.isdir("/data") else "tm_player_stats.json"
TM_STATS_BOT = contextvars.ContextVar("tm_stats_bot", default=None)   # id бота: у копии свой файл статистики


def tm_stats_file() -> str:
    """Файл статистики игроков: свой у бота с "player_stats_file", иначе общий TM_STATS_FILE."""
    bot_id = TM_STATS_BOT.get()
    name = CONFIGS.get(bot_id, {}).get("player_stats_file") if bot_id else None
    if not name:
        return TM_STATS_FILE
    return ("/data/" if os.path.isdir("/data") else "") + name
TM_SORTS = {"goals": "голам", "assists": "ассистам", "saves": "сейвам", "matches": "матчам"}
TM_POS_RE = re.compile(r"^\s*([A-Za-zА-Яа-яЁё]{2,4})[\s.:\-–]+(\S.*?)\s*$")
TM_TEAM_RE = re.compile(r"^\s*состав\s*(?:команды)?\s*[:\-–]?\s*(.+?)\s*$", re.I)
TM_HINT_RE = re.compile(r"\d+\s*[:\-–]\s*\d+|гол|забил|ассист|сейв|пас\b", re.I)
TM_POSITIONS = {"ГК", "GK", "ЦЗ", "CB", "ЛЗ", "LB", "ПЗ", "RB", "ЦП", "CDM", "ЦАП", "CAM", "ЦОП", "CM",
                "ЛВ", "LW", "ПВ", "RW", "НАП", "ST", "ФРВ", "FRW", "ЛП", "LM", "ПП", "RM"}
TM_LOCK = asyncio.Lock()
BUILD_VERSION = "tm-stats-2024-4"


TM_USERNAME_RE = re.compile(r"^\s*@|[A-Za-z0-9]+_[A-Za-z0-9_]+|\d{3,}\s*$")


def tm_is_username(nick: str) -> bool:
    """Ник похож на юзернейм Telegram (@имя, имя_0, имя1234) — в статистике такой не считаем."""
    return bool(TM_USERNAME_RE.search(str(nick or "")))


def tm_parse_squad(text: str):
    """Состав -> (команда, [[позиция, ник], ...]) или None, если это не состав."""
    players, other, team = [], [], None
    for ln in (text or "").splitlines():
        ln = tm_fix_mojibake(ln).strip()      # текст могли прислать в битой кодировке
        if not ln:
            continue
        mt = TM_POS_RE.match(ln)
        if mt and mt.group(1).upper() in TM_POSITIONS:
            players.append([mt.group(1).upper(), mt.group(2).strip()])
            continue
        mt = TM_TEAM_RE.match(ln)
        if mt:
            team = mt.group(1)
        else:
            other.append(ln)
    team = (team or (other[0] if other else "")).strip(" :-–«»\"'")
    if len(players) < 3 or not team:
        return None
    return team, players


def tm_fix_mojibake(s: str) -> str:
    """«РЎР°РЅСЃ» -> «Санс»: UTF-8, однажды прочитанный как cp1251/cp1252."""
    for enc in ("cp1251", "cp1252"):
        try:
            fixed = s.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if fixed != s:
            return fixed
    return s


def tm_ents(entities) -> list:
    """Сущности сообщения -> [(тип, смещение, длина, id эмодзи)]: можно хранить в state."""
    out = []
    for e in entities or []:
        if isinstance(e, (tuple, list)):
            out.append((e[0], e[1], e[2], e[3] if len(e) > 3 else None))
        else:
            out.append((getattr(e, "type", None), getattr(e, "offset", 0), getattr(e, "length", 0),
                        getattr(e, "custom_emoji_id", None)))
    return out


def tm_u16_len(text: str) -> int:
    """Длина в UTF-16 code units: так Telegram считает смещения сущностей."""
    return sum(2 if ord(ch) > 0xFFFF else 1 for ch in text or "")


def tm_emoji_html(text: str, marks: list) -> str:
    """Текст + метки (смещение, длина, id в UTF-16) -> HTML с премиум-эмодзи <tg-emoji>."""
    starts, pos = {}, 0
    for i, ch in enumerate(text):
        starts[pos] = i
        pos += 2 if ord(ch) > 0xFFFF else 1
    pieces, cur = [], 0
    for off, length, eid in sorted(marks):
        a, b = starts.get(off), starts.get(off + length)
        if a is None or b is None or a < cur or b <= a:
            continue
        pieces.append(html.escape(text[cur:a]))
        pieces.append(f'<tg-emoji emoji-id="{eid}">{html.escape(text[a:b])}</tg-emoji>')
        cur = b
    pieces.append(html.escape(text[cur:]))
    return "".join(pieces)


def tm_premium_value(text: str, value: str, ents: list) -> str:
    """Значение из сообщения -> HTML с премиум-эмодзи. Если своих эмодзи нет — значение как есть."""
    if not value or not ents:
        return value
    pos = (text or "").find(value)
    if pos < 0:
        return value
    base, length = tm_u16_len(text[:pos]), tm_u16_len(value)
    marks = [(off - base, ln, eid) for typ, off, ln, eid in ents
             if typ == "custom_emoji" and eid and base <= off and off + ln <= base + length]
    return tm_emoji_html(value, marks) if marks else value


def _tm_stats_load() -> dict:
    st = load_json(tm_stats_file())
    st.setdefault("squads", {})   # команда (lower) -> {"name", "players": [[позиция, ник]]}
    st.setdefault("players", {})  # ник (lower) -> база: {"name", "pos", "goals", "assists", "saves", "matches"}
    st.setdefault("matches", {})  # "дата|команда|команда" -> {"a", "b", "roster", "msgs", "res", "final"}
    fixed = False
    players = {}
    for key, row in st["players"].items():
        name = tm_fix_mojibake(str(row.get("name") or key))
        pos = tm_fix_mojibake(str(row.get("pos") or ""))
        if name != row.get("name") or pos != row.get("pos"):
            row["name"], row["pos"] = name, pos
            fixed = True
        players[name.lower()] = row
    if set(players) != set(st["players"]):
        st["players"] = players
        fixed = True
    # Одинаковые ники, написанные кириллицей и латиницей («Санс» и «Sans»), — один игрок: сливаем сами
    merged, by_norm = {}, {}
    for key, row in st["players"].items():
        norm = tm_norm_nick(row.get("name") or key)
        if norm not in by_norm:
            by_norm[norm] = key
            merged[key] = row
            continue
        keep = merged[by_norm[norm]]
        if row.get("matches", 0) > keep.get("matches", 0):
            keep["name"] = row.get("name") or keep.get("name")
            keep["pos"] = row.get("pos") or keep.get("pos")
        for field in ("goals", "assists", "saves", "matches"):
            keep[field] = keep.get(field, 0) + row.get(field, 0)
        fixed = True
    if len(merged) != len(st["players"]):
        st["players"] = merged
    for k, v in list(st["squads"].items()):   # старый формат: команда -> список
        if isinstance(v, list):
            del st["squads"][k]
            st["squads"][k.lower()] = {"name": k, "players": v}
    squads = {}
    for key, sq in st["squads"].items():
        name = tm_fix_mojibake(str(sq.get("name") or key))
        players = [[pos, tm_fix_mojibake(str(nick))] for pos, nick in sq.get("players", [])]
        if name != sq.get("name") or players != sq.get("players"):
            fixed = True
        squads[name.lower()] = {"name": name, "players": players}
    if set(squads) != set(st["squads"]):
        fixed = True
    st["squads"] = squads
    if fixed:
        atomic_dump(tm_stats_file(), st)
    return st


def _tm_row(name: str, pos: str = "") -> dict:
    return {"name": name, "pos": pos, "goals": 0, "assists": 0, "saves": 0, "matches": 0}


TM_TRANSLIT = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
               "з": "z", "и": "i", "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
               "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "ts",
               "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu", "я": "ya"}


def tm_norm_nick(s: str) -> str:
    """Ник для сравнения: без регистра, пробелов и значков; кириллица приводится к латинице."""
    low = "".join(TM_TRANSLIT.get(ch, ch) for ch in (s or "").lower())
    return re.sub(r"[^0-9a-z]", "", low)


def tm_lev(a: str, b: str) -> int:
    """Расстояние Левенштейна: сколько символов надо заменить/добавить/убрать."""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def tm_similar_nicks(a: str, b: str) -> bool:
    """«Mr Penis» = «mrpenis»; «Харзикк» ≈ «Харзик». Строго: короткие ники не сливаем."""
    na, nb = tm_norm_nick(a), tm_norm_nick(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if min(len(na), len(nb)) < 4:
        return False
    return tm_lev(na, nb) <= (1 if min(len(na), len(nb)) < 6 else 2)


def tm_lookup_key(st: dict, nick: str):
    """Ключ игрока: точное совпадение, иначе единственный похожий. None — новый игрок."""
    n = str(nick).strip().lower().lstrip("@")
    if n in st["players"]:
        return n
    hits = [k for k, row in st["players"].items() if tm_similar_nicks(row.get("name") or k, nick)]
    return hits[0] if len(hits) == 1 else None


def tm_similar_keys(st: dict, nick: str) -> list:
    return [k for k, row in st["players"].items() if tm_similar_nicks(row.get("name") or k, nick)]


def tm_save_squad(team: str, players: list):
    st = _tm_stats_load()
    merged = []
    for pos, nick in players:
        if tm_is_username(nick):        # юзернеймы (@имя, имя_0) в статистике не считаем
            continue
        key = tm_lookup_key(st, nick)      # ник с опечаткой сливаем с уже известным
        if key:
            nick = st["players"][key].get("name") or nick
        merged.append([pos, nick])
    st["squads"][team.lower()] = {"name": team, "players": merged}
    for pos, nick in merged:
        row = st["players"].setdefault(nick.lower(), _tm_row(nick, pos))
        row["name"], row["pos"] = nick, pos
    atomic_dump(tm_stats_file(), st)


def tm_find_team(st: dict, name: str):
    """Ключ команды по названию от ИИ: точное совпадение, иначе единственное частичное."""
    n = (name or "").strip().lower()
    if not n:
        return None
    if n in st["squads"]:
        return n
    hits = [k for k in st["squads"] if n in k or k in n]
    return hits[0] if len(hits) == 1 else None


def tm_totals(st: dict) -> dict:
    """Итог по игрокам: база + все проверенные матчи. Старые написания ников идут в текущую запись."""
    tot = {k: dict(v) for k, v in st["players"].items()}
    by_norm = {tm_norm_nick(v.get("name") or k): k for k, v in tot.items()}

    def key_of(nick: str) -> str:
        norm = tm_norm_nick(nick)
        return by_norm.get(norm) or nick.lower()

    for rec in st["matches"].values():
        res = rec.get("res") or {}
        if not res.get("ok"):
            continue
        for nick in rec.get("roster", []):
            tot.setdefault(key_of(nick), _tm_row(nick))["matches"] += 1
        for field in ("goals", "assists", "saves"):
            for nick, n in res.get(field, {}).items():
                tot.setdefault(key_of(nick), _tm_row(nick))[field] += n
    return tot


OPEN_HOUR = 7    # с 07:00 бот принимает заявки
CLOSE_HOUR = 0   # в 00:00 бот закрывается и подводит итоги дня
NEED_USERNAME = (
    "Чтобы подать заявку, установите username в настройках Telegram "
    "(Настройки → Имя пользователя) и отправьте заявку ещё раз."
)
CLOSED_TEXT = "🔒 Приём заявок закрыт. Бот работает с 07:00 до 00:00 по МСК. Возвращайтесь утром!"


def is_open(now=None, bot_id=None) -> bool:
    cfg = CONFIGS.get(bot_id, {}) if bot_id is not None else {}
    if cfg.get("always_open"):
        return True  # бот без расписания: принимает заявки круглосуточно
    if bot_id is not None and bot_id in MANUALLY_CLOSED:
        return False
    hour = (now or datetime.now(MSK)).hour
    open_h = int(cfg.get("open_hour", OPEN_HOUR))
    close_h = int(cfg.get("close_hour", CLOSE_HOUR))
    if open_h == close_h:
        return True  # одинаковые часы — значит круглосуточно
    return not (close_h <= hour < open_h)


# ---------- Кулдаун между заявками ----------
COOLDOWN_SECONDS = 30
LAST_SUBMIT = {}  # (id бота, id пользователя) -> время последней заявки

MANUALLY_CLOSED = set()


def save_blacklist():
    try:
        atomic_dump(BLACKLIST_FILE, BLACKLIST)
    except Exception:
        logging.exception("Не удалось сохранить чёрный список")


def save_weekly_stats():
    try:
        atomic_dump(WEEKLY_STATS_FILE, WEEKLY_STATS)
    except Exception:
        logging.exception("Не удалось сохранить недельную статистику")


def feature_enabled(bot_id: int) -> bool:
    return bool(CONFIGS.get(bot_id, {}).get("new_features"))


def is_blacklisted(bot_id: int, user_id: int) -> bool:
    return str(user_id) in BLACKLIST.get(str(bot_id), [])


def panel_allowed(bot_id: int, user_id: int) -> bool:
    cfg = CONFIGS.get(bot_id, {})
    allowed = set(cfg.get("owners", [])) | set(cfg.get("admin_managers", []))
    return feature_enabled(bot_id) and user_id in allowed


def cooldown_left(bot_id: int, user_id: int) -> int:
    """Сколько секунд осталось ждать до следующей заявки (0 — можно подавать)."""
    sent = LAST_SUBMIT.get((bot_id, user_id))
    if sent is None:
        return 0
    seconds = int(CONFIGS.get(bot_id, {}).get("cooldown", COOLDOWN_SECONDS))
    left = seconds - (time.monotonic() - sent)
    if left <= 0:
        LAST_SUBMIT.pop((bot_id, user_id), None)
        return 0
    return int(left) + 1


# ---------- Статистика админов за день ----------
# /data на Amvera сохраняется между перезапусками
STATS_FILE = "/data/stats.json" if os.path.isdir("/data") else "stats.json"


def atomic_dump(path: str, obj):
    """Запись через временный файл: при сбое старый файл не портится."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


def load_json(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception:
        logging.exception("Не удалось прочитать %s", path)
        return {}


BLACKLIST_FILE = "/data/blacklist.json" if os.path.isdir("/data") else "blacklist.json"
WEEKLY_STATS_FILE = "/data/weekly_admin_stats.json" if os.path.isdir("/data") else "weekly_admin_stats.json"
BLACKLIST = load_json(BLACKLIST_FILE)
WEEKLY_STATS = load_json(WEEKLY_STATS_FILE)

# Статистика админов за всё время (не сбрасывается ни днём, ни неделей)
TOTAL_STATS_FILE = "/data/total_admin_stats.json" if os.path.isdir("/data") else "total_admin_stats.json"
TOTAL_STATS = load_json(TOTAL_STATS_FILE)


def save_total_stats():
    try:
        atomic_dump(TOTAL_STATS_FILE, TOTAL_STATS)
    except Exception:
        logging.exception("Не удалось сохранить статистику за всё время")
SPONSORS_FILE = "/data/sponsors.json" if os.path.isdir("/data") else "sponsors.json"
SPONSORS = load_json(SPONSORS_FILE)

SETTINGS_FILE = "/data/third_bot_settings.json" if os.path.isdir("/data") else "third_bot_settings.json"
PERSISTED_SETTINGS = load_json(SETTINGS_FILE)
for _bot_id, _settings in PERSISTED_SETTINGS.items():
    try:
        _id = int(_bot_id)
        if _id in CONFIGS and CONFIGS[_id].get("new_features") and isinstance(_settings, dict):
            saved = dict(_settings)
            saved_info = dict(saved.get("info") or {})
            saved_info.pop("mirror", None)  # текст «Зеркало» всегда берём из кода
            saved["info"] = {**CONFIGS[_id].get("info", {}), **saved_info}
            CONFIGS[_id].update(saved)
    except (TypeError, ValueError):
        continue


def save_feature_settings(bot_id: int):
    PERSISTED_SETTINGS[str(bot_id)] = {
        "info": CONFIGS[bot_id].get("info", {}),
        "start_banner": CONFIGS[bot_id].get("start_banner", ""),
    }
    try:
        atomic_dump(SETTINGS_FILE, PERSISTED_SETTINGS)
    except Exception:
        logging.exception("Не удалось сохранить настройки третьего бота")


# Что владелец менял командами: часы работы, кулдаун, лимит варнов, приветствие.
# Хранится отдельно и применяется при старте, чтобы не править файл.
OWNER_FILE = "/data/owner_settings.json" if os.path.isdir("/data") else "owner_settings.json"
OWNER_SETTINGS = load_json(OWNER_FILE)
if not isinstance(OWNER_SETTINGS, dict):
    OWNER_SETTINGS = {}
for _bid, _ov in OWNER_SETTINGS.items():
    try:
        _cfg = CONFIGS.get(int(_bid))
    except (TypeError, ValueError):
        continue
    if _cfg is None or not isinstance(_ov, dict):
        continue
    for _k in ("always_open", "open_hour", "close_hour", "cooldown", "warn_limit", "start_text"):
        if _k in _ov:
            _cfg[_k] = _ov[_k]


def owner_save(bot_id: int, **values):
    OWNER_SETTINGS.setdefault(str(bot_id), {}).update(values)
    try:
        atomic_dump(OWNER_FILE, OWNER_SETTINGS)
    except Exception:
        logging.exception("Не удалось сохранить настройки владельца")


def load_stats() -> dict:
    return load_json(STATS_FILE)


STATS = load_stats()


def save_stats():
    try:
        atomic_dump(STATS_FILE, STATS)
    except Exception:
        logging.exception("Не удалось сохранить статистику")


def add_stat(bot_id: int, admin, field: str):
    TOTAL_STATS.setdefault(str(bot_id), {})
    trow = TOTAL_STATS[str(bot_id)].setdefault(str(admin.id), {"name": admin.full_name, "acc": 0, "rej": 0})
    trow["name"] = admin.full_name
    trow[field] = trow.get(field, 0) + 1
    save_total_stats()
    admins = STATS.setdefault(str(bot_id), {})
    row = admins.setdefault(str(admin.id), {"name": admin.full_name, "acc": 0, "rej": 0})
    row["name"] = admin.full_name
    row[field] += 1
    save_stats()
    week = datetime.now(MSK).strftime("%G-W%V")
    weekly_bot = WEEKLY_STATS.setdefault(str(bot_id), {})
    if weekly_bot.get("week") != week:
        weekly_bot.clear()
        weekly_bot["week"] = week
        weekly_bot["admins"] = {}
    weekly_row = weekly_bot.setdefault("admins", {}).setdefault(
        str(admin.id), {"name": admin.full_name, "acc": 0, "rej": 0, "daily": {}}
    )
    weekly_row["name"] = admin.full_name
    weekly_row[field] = weekly_row.get(field, 0) + 1
    day = datetime.now(MSK).date().isoformat()
    weekly_row.setdefault("daily", {}).setdefault(day, {"acc": 0, "rej": 0})[field] += 1
    save_weekly_stats()


def best_admin_text(bot_id: int) -> str:
    admins = STATS.get(str(bot_id), {})
    if not admins:
        return "🏆 Лучший админ дня: сегодня заявок никто не обработал."
    ranked = sorted(admins.values(), key=lambda r: r["acc"] + r["rej"], reverse=True)
    lines = [
        f"{i}. {r['name']} — {r['acc']}✅ | {r['rej']}❌"
        for i, r in enumerate(ranked[:5], 1)
    ]
    return f"🏆 Лучший админ дня: {ranked[0]['name']}\n\n" + "\n".join(lines)


def best_admin_short(bot_id: int) -> str:
    admins = STATS.get(str(bot_id), {})
    if not admins:
        return ""
    best = max(admins.values(), key=lambda r: r["acc"] + r["rej"])
    return f"🏆 Лучший админ дня: {best['name']} — {best['acc']}✅ | {best['rej']}❌"


def weekly_admin_summary(bot_id: int, week_key: str = None) -> str:
    """week_key (например «2026-W44»): если в данных другая неделя, итогов за эту неделю нет."""
    week = WEEKLY_STATS.get(str(bot_id), {})
    if week_key and week.get("week") != week_key:
        week = {}
    admins = week.get("admins", {})
    if not admins:
        return "📊 Итоги недели: заявок за неделю не обработано."
    ranked = sorted(admins.values(), key=lambda r: r.get("acc", 0) + r.get("rej", 0), reverse=True)
    lines = [f"{i}. {r.get('name', 'Админ')} — {r.get('acc', 0)}✅ | {r.get('rej', 0)}❌"
             for i, r in enumerate(ranked[:5], 1)]
    winner = ranked[0]
    return ("📊 Итоги недели\n\n" + "\n".join(lines) +
            f"\n\n🏆 Лучший админ недели: {winner.get('name', 'Админ')}")


async def scheduler(bots: list):
    """Каждые 20 секунд проверяет время: в 00:00 закрывает приём, в 07:00 открывает."""
    done = set()
    while True:
        try:
            now = datetime.now(MSK)
            today = now.date().isoformat()
            for action, hour in (("close", CLOSE_HOUR), ("open", OPEN_HOUR)):
                key = (action, today)
                if now.hour == hour and now.minute < 5 and key not in done:
                    done.add(key)
                    for bot in bots:
                        if CONFIGS[bot.id].get("disabled"):
                            continue
                        if CONFIGS[bot.id].get("always_open"):
                            # Бот работает круглосуточно: в 00:00 просто итоги дня — лучший админ дня.
                            if action == "close" and CONFIGS[bot.id].get("daily_best"):
                                channel = CONFIGS[bot.id].get("channel")
                                if channel:
                                    text = best_admin_short(bot.id) or \
                                        f"🏆 Лучший админ дня ({today}): сегодня заявок никто не обработал."
                                    # В понедельник в 00:00 публикуем итоги завершившейся недели.
                                    if now.weekday() == 0:
                                        text += "\n\n" + weekly_admin_summary(
                                            bot.id, (now - timedelta(hours=1)).strftime("%G-W%V"))
                                    try:
                                        outgoing, mode = prepare(bot.id, text)
                                        await bot.send_message(channel, outgoing, parse_mode=mode)
                                    except Exception:
                                        logging.exception("Не удалось отправить «лучший админ дня» в канал %s", channel)
                                STATS.pop(str(bot.id), None)   # дневная статистика начинается заново
                            continue
                        channel = CONFIGS[bot.id]["channel"]
                        try:
                            if action == "close":
                                text = f"🔒 Приём заявок закрыт. Причина: плановое закрытие. Ждём вас завтра с {OPEN_HOUR:02d}:00 (МСК)!"
                                winner = best_admin_short(bot.id)
                                if winner:
                                    text += "\n\n" + winner
                                # В понедельник в 00:00 публикуем итоги завершившейся недели.
                                if now.weekday() == 0:
                                    text += "\n\n" + weekly_admin_summary(
                                        bot.id, (now - timedelta(hours=1)).strftime("%G-W%V")
                                    )
                            else:
                                me = await bot.me()
                                text = f"🔓 Приём заявок открыт! Подавайте заявки в боте @{me.username}"
                            text, mode = prepare(bot.id, text)
                            await bot.send_message(channel, text, parse_mode=mode)
                        except Exception:
                            logging.exception("Не удалось отправить объявление в канал %s", channel)
                        if action == "open":
                            MANUALLY_CLOSED.discard(bot.id)
                        if action == "close":
                            STATS.pop(str(bot.id), None)
                    if action == "close":
                        save_stats()
        except Exception:
            logging.exception("Ошибка планировщика")
        await asyncio.sleep(20)


class Form(StatesGroup):
    text = State()
    media = State()  # одно необязательное фото или видео к заявке
    preview = State()
    reason = State()
    solution = State()  # ответ админа на обращение в тех. поддержку


class AdminPanel(StatesGroup):
    edit_info = State()
    set_banner = State()
    write_as_bot = State()
    write_chat = State()  # ожидание ID чата для «Написать от лица бота»
    close_reason = State()
    ban_target = State()
    sng_reason = State()
    warn_target = State()
    warn_reason = State()
    sng_target = State()
    sng_payee = State()
    sng_preview = State()
    sng_edit = State()
    sponsor_add = State()
    sponsor_remove = State()


dp = Dispatcher()

# Заявки, по которым уже нажали «Принять» или «Отклонить» (защита от двойного нажатия)
PROCESSED = set()
# Пользователи, чья заявка сейчас отправляется (защита от двойного нажатия)
SUBMITTING = set()
# Необязательное вложение заявки: (bot_id, admin_chat_id, admin_message_id) -> (type, file_id)
PENDING_MEDIA = {}
# Опубликованные в канал заявки: (bot_id, chat_id, admin_message_id) -> {"chat", "ids"}; для кнопки «Отменить публикацию»
PUBLISHED = {}

DISABLED_TEXT = "⛔ Бот отключён."


def bot_disabled(event, bot: Bot) -> bool:
    return bool(CONFIGS[bot.id].get("disabled"))


@dp.message(bot_disabled)
async def disabled_message(message: Message):
    if message.chat.type == "private":
        await message.answer(DISABLED_TEXT)


@dp.callback_query(bot_disabled)
async def disabled_callback(call: CallbackQuery):
    await call.answer(DISABLED_TEXT, show_alert=True)


CAPTION_LIMIT = 1024


def fit_caption(original: str, tail: str) -> str:
    """original + tail, но не длиннее лимита подписи Telegram (режется середина original)."""
    room = CAPTION_LIMIT - len(tail) - 1
    if len(original) > room:
        original = original[:max(room, 0)] + "…"
    return original + tail


EXTRA_TITLES = {"menu_profile": "👤 Профиль", "menu_stats": "📊 Статистика", "menu_bets": "🎰 Ставки",
                "menu_nations": "🌍 Сборные", "menu_admin": "🛠 Админ-панель", "menu_players_stats": "📈 Статистика игроков",
                "so2:mmr::0": "🎯 Статистика Standoff 2",
                "hltv_me": "👤 Мой профиль", "hltv_find": "🔎 Найти игрока", "hltv_top": "🏆 Топ игроков"}


def title_of(key: str, bot_id: int = None) -> str:
    if key in EXTRA_TITLES:
        return EXTRA_TITLES[key]
    if key in REQUESTS:
        return (get_req(bot_id, key) if bot_id else REQUESTS[key])["title"]
    return INFO_TITLES[key]


MODES_FILE = "/data/modes.json" if os.path.isdir("/data") else "modes.json"


def _load_modes() -> dict:
    try:
        with open(MODES_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


MODES = _load_modes()  # {id бота: {id пользователя: ключ режима}}
CURRENT_USER_ID = None  # заполняется ниже (ContextVar)


def bot_mode(bot_id: int, uid: int = None) -> str:
    """Режим конкретного пользователя (по умолчанию первый из cfg['modes'], обычно club)."""
    modes = CONFIGS.get(bot_id, {}).get("modes")
    if not modes:
        return ""
    uid = uid if uid is not None else (CURRENT_USER_ID.get() if CURRENT_USER_ID else None)
    book = MODES.get(str(bot_id))
    saved = book.get(str(uid)) if isinstance(book, dict) and uid is not None else None
    return saved if saved in modes else next(iter(modes))


def mode_cfg(bot_id: int) -> dict:
    modes = CONFIGS.get(bot_id, {}).get("modes") or {}
    return modes.get(bot_mode(bot_id), {})


def start_text_of(bot_id: int) -> str:
    return mode_cfg(bot_id).get("start_text") or CONFIGS[bot_id]["start_text"]


FLAGS = {
    "россия": "🇷🇺", "беларусь": "🇧🇾", "украина": "🇺🇦", "казахстан": "🇰🇿", "узбекистан": "🇺🇿",
    "азербайджан": "🇦🇿", "армения": "🇦🇲", "грузия": "🇬🇪", "кыргызстан": "🇰🇬", "таджикистан": "🇹🇯",
    "молдова": "🇲🇩", "бразилия": "🇧🇷", "аргентина": "🇦🇷", "уругвай": "🇺🇾", "колумбия": "🇨🇴",
    "чили": "🇨🇱", "эквадор": "🇪🇨", "парагвай": "🇵🇾", "перу": "🇵🇪", "мексика": "🇲🇽", "сша": "🇺🇸",
    "канада": "🇨🇦", "франция": "🇫🇷", "германия": "🇩🇪", "испания": "🇪🇸", "италия": "🇮🇹",
    "португалия": "🇵🇹", "англия": "🏴\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F",
    "нидерланды": "🇳🇱", "голландия": "🇳🇱", "бельгия": "🇧🇪", "хорватия": "🇭🇷", "сербия": "🇷🇸",
    "швейцария": "🇨🇭", "австрия": "🇦🇹", "дания": "🇩🇰", "швеция": "🇸🇪", "норвегия": "🇳🇴",
    "польша": "🇵🇱", "чехия": "🇨🇿", "турция": "🇹🇷", "греция": "🇬🇷", "румыния": "🇷🇴", "венгрия": "🇭🇺",
    "япония": "🇯🇵", "южная корея": "🇰🇷", "корея": "🇰🇷", "китай": "🇨🇳", "иран": "🇮🇷", "саудовская аравия": "🇸🇦",
    "австралия": "🇦🇺", "марокко": "🇲🇦", "египет": "🇪🇬", "сенегал": "🇸🇳", "нигерия": "🇳🇬", "гана": "🇬🇭",
    "кабо-верде": "🇨🇻", "словакия": "🇸🇰", "словения": "🇸🇮", "финляндия": "🇫🇮", "ирландия": "🇮🇪", "болгария": "🇧🇬", "босния": "🇧🇦", "албания": "🇦🇱", "исландия": "🇮🇸", "литва": "🇱🇹", "латвия": "🇱🇻", "эстония": "🇪🇪", "камерун": "🇨🇲", "алжир": "🇩🇿", "тунис": "🇹🇳", "юар": "🇿🇦", "кот-д'ивуар": "🇨🇮", "катар": "🇶🇦",
}


def with_flag(name: str) -> str:
    flag = FLAGS.get((name or "").strip().lower().replace("ё", "е"))
    return f"{flag} {name.strip()}" if flag else name


def get_req(bot_id: int, kind: str) -> dict:
    """Заявка с учётом личных настроек конкретного бота (overrides)."""
    req = dict(REQUESTS[kind])
    req.update(CONFIGS[bot_id].get("overrides", {}).get(kind, {}))
    req.update(mode_cfg(bot_id).get("overrides", {}).get(kind, {}))
    return req


def prepare(bot_id: int, text: str):
    """Возвращает (текст, parse_mode). Если у бота bold=True, текст публикуется жирным."""
    if "<tg-emoji" in (text or ""):          # текст уже собран как HTML (свои эмодзи в заявке)
        return (f"<b>{text}</b>" if CONFIGS[bot_id].get("bold") else text), "HTML"
    if CONFIGS[bot_id].get("bold"):
        return f"<b>{html.escape(text)}</b>", "HTML"
    return text, None


def main_menu(bot_id: int) -> InlineKeyboardMarkup:
    cols = CONFIGS[bot_id].get("columns", 1)
    buttons = [
        InlineKeyboardButton(text=title_of(k, bot_id), callback_data=k)
        for k in (mode_cfg(bot_id).get("order") or CONFIGS[bot_id].get("order", ORDER))
    ]
    rows = [buttons[n:n + cols] for n in range(0, len(buttons), cols)]
    modes = CONFIGS[bot_id].get("modes")
    if modes:
        label = modes[bot_mode(bot_id)].get("label", bot_mode(bot_id))
        rows.append([InlineKeyboardButton(text=f"🔄 Режим: {label}", callback_data="switch_mode")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def safe_edit(message, text, **kwargs):
    """edit_text, который не падает: если сообщение с фото/без текста — удаляет его и шлёт новое;
    если текст не изменился — молча ничего не делает."""
    try:
        return await message.edit_text(text, **kwargs)
    except TelegramBadRequest as error:
        if "message is not modified" in str(error):
            return None
        try:
            await message.delete()
        except Exception:
            pass
        return await message.answer(text, **kwargs)


def back_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]]
    )


def parse_fields(text: str, fields: list) -> dict:
    """Разбирает заполненный шаблон «Поле: значение». Переносы строк внутри значения сохраняются."""
    labels = {label.lower(): key for label, key in fields}
    for label, key in fields:  # «ВИП: наш или ваш» принимаем и как просто «ВИП»
        if ":" in label:
            labels.setdefault(label.split(":", 1)[0].strip().lower(), key)
    values = {key: "" for _, key in fields}
    current = None
    for line in text.splitlines():
        head, sep, tail = line.partition(":")
        full = next((l for l in labels if ":" in l and line.strip().lower().startswith(l + ":")), None)
        if full:  # подпись с двоеточием внутри, например «ВИП: наш или ваш»
            current = labels[full]
            values[current] = line.strip()[len(full) + 1:].strip()
        elif sep and head.strip().lower() in labels:
            current = labels[head.strip().lower()]
            values[current] = tail.strip()
        elif current and line.strip():
            values[current] += "\n" + line.strip()
    return values


def sponsor_entries(bot_id: int) -> list:
    entries = SPONSORS.get(str(bot_id), [])
    if not isinstance(entries, list):
        return []
    return [entry for entry in entries if isinstance(entry, dict) and entry.get("chat") is not None]


def subscription_url(chat, saved_url: str = "") -> str:
    if saved_url:
        return saved_url
    value = str(chat or "").strip()
    if value.startswith("https://t.me/"):
        return value
    if value.startswith("@"):
        value = value[1:]
    if re.fullmatch(r"[A-Za-z0-9_]{5,}", value):
        return f"https://t.me/{value}"
    return ""


async def missing_subs(bot: Bot, user_id: int) -> list:
    """Объединяет обязательные и динамические каналы, где не найдена подписка."""
    cfg = CONFIGS[bot.id]
    targets = []
    seen = set()
    for item in cfg.get("required_subs", []):
        try:
            title, chat = item[0], item[1]
        except (TypeError, IndexError):
            logging.warning("Некорректная запись required_subs для бота %s: %r", bot.id, item)
            continue
        key = str(chat).strip().lower()
        if key and key not in seen:
            targets.append((str(title), chat, subscription_url(chat)))
            seen.add(key)
    for entry in sponsor_entries(bot.id):
        chat = entry.get("chat")
        key = str(chat).strip().lower()
        if key and key not in seen:
            targets.append((str(entry.get("title") or entry.get("username") or "Канал-спонсор"), chat,
                            subscription_url(chat, entry.get("url", ""))))
            seen.add(key)

    result = []
    for title, chat, url in targets:
        try:
            member = await bot.get_chat_member(chat, user_id)
            not_member = member.status in ("left", "kicked") or (
                member.status == "restricted" and not getattr(member, "is_member", True)
            )
            if not_member:
                result.append((title, chat, url))
        except Exception:
            logging.warning("Не удалось проверить подписку на %s (бот должен быть админом канала)", chat)
    return result


def subs_message(missing: list):
    text = "🔒 Чтобы пользоваться ботом, подпишитесь на каналы ниже, затем нажмите «Я подписался»:"
    rows = []
    for title, chat, url in missing:
        if url:
            label = f"{title} {chat if str(chat).startswith('@') else ''}".strip()
            rows.append([InlineKeyboardButton(text=label[:64], url=url)])
        else:
            rows.append([InlineKeyboardButton(text=f"{title} — открыть канал вручную", callback_data="check_subs")])
    rows.append([InlineKeyboardButton(text="✅ Я подписался", callback_data="check_subs")])
    return text, InlineKeyboardMarkup(inline_keyboard=rows)

@dp.message(CommandStart())
async def start(message: Message, state: FSMContext, bot: Bot):
    await state.clear()
    if CONFIGS[bot.id].get("use_db") and db is not None:
        try:  # игрок попадает в базу сам, обязательной регистрации нет
            await db.run(db.upsert_player, message.from_user.id, message.from_user.username)
        except Exception:
            logging.exception("Не удалось записать игрока в базу")
    missing = await missing_subs(bot, message.from_user.id)
    if missing:
        text, kb = subs_message(missing)
        return await message.answer(text, reply_markup=kb)
    cfg = CONFIGS[bot.id]
    banner = cfg.get("start_banner") if feature_enabled(bot.id) else ""
    if banner:
        await message.answer_photo(banner, caption=start_text_of(bot.id), reply_markup=main_menu(bot.id))
    else:
        await message.answer(start_text_of(bot.id), reply_markup=main_menu(bot.id))
    if cfg.get("league_guide") and message.chat.type == "private" and panel_allowed(bot.id, message.from_user.id):
        await message.answer(LEAGUE_GUIDE)
    if app_keyboard(bot.id):
        await message.answer("📱 Заявки можно подать через приложение: кнопка «Приложение» под полем ввода.",
                             reply_markup=app_keyboard(bot.id))


LEAGUE_GUIDE = (
    "👋 Вы владелец. Бот делает две вещи:\n\n"
    "1️⃣ МЕНЮ ДЛЯ ИГРОКОВ (то, что вы видите выше). Игрок нажимает кнопку, заполняет заявку — она приходит "
    "в ГРУППУ АДМИНОВ с кнопками «Принять / Отклонить». После «Принять» бот сам публикует её в канал. "
    "Настройки и бан — /admin.\n\n"
    "2️⃣ ЛИГА (Копа Америка). Команды пишутся в ГРУППЕ АДМИНОВ:\n"
    "• /rep Бразилия @username — назначить представителя клуба (ему бот пишет в лс)\n"
    "• /tour 22.11.26 13:00 | 1 тур — выложить расписание (со следующих строк пары: «Бразилия / Аргентина»)\n"
    "• дальше всё само: за 40 мин бот выкладывает отпись в канал, команды пишут название под постом — "
    "бот ставит ✅, если не отписались — тех. поражение, потом следующий тур\n"
    "• /res Бразилия 2:1 Аргентина — записать результат · /table — таблица · /raspis — что сейчас идёт\n\n"
    "🔎 Не работает? Напишите /check в группе админов — бот проверит права и настройки и скажет, что исправить.\n"
    "📖 Все команды лиги: /help в группе админов."
)


# ---------- Команды обычных игроков (боты с use_db, сейчас только 7 бот) ----------
def db_enabled(event, bot: Bot) -> bool:
    return bool(CONFIGS.get(bot.id, {}).get("use_db")) and db is not None


def who(nick, username, tg_id) -> str:
    """Как показать человека: ник Roblox, иначе @юзернейм, иначе ID."""
    if nick:
        return nick + (f" (@{username})" if username else "")
    if username:
        return f"@{username}"
    return f"ID {tg_id}" if tg_id else "не назначен"


def split_text(text: str, limit: int = 3800) -> list:
    """Режет длинный текст по строкам под лимит Telegram."""
    parts, cur = [], ""
    for line in text.split("\n"):
        if cur and len(cur) + len(line) + 1 > limit:
            parts.append(cur)
            cur = ""
        cur += ("\n" if cur else "") + line
    if cur:
        parts.append(cur)
    return parts or [""]


async def reply_long(message: Message, text: str):
    for part in split_text(text):
        await message.answer(part)


@dp.message(Command("id"), db_enabled)
async def cmd_id(message: Message):
    u = message.from_user
    await message.answer(
        f"🆔 Ваш Telegram ID: <code>{u.id}</code>\n"
        f"👤 Юзернейм: {('@' + u.username) if u.username else 'не указан'}",
        parse_mode="HTML",
    )


@dp.message(Command("clubs"), db_enabled)
async def cmd_clubs(message: Message):
    rows = await db.run(db.list_clubs_with_owner)
    if not rows:
        return await message.answer("🏟 Клубов пока нет.")
    lines = [f"{i}. {r['name']} — ВЛД: {who(r['owner_nick'], r['owner_username'], r['owner_tg_id'])}"
             for i, r in enumerate(rows, 1)]
    await reply_long(message, "🏟 Клубы:\n\n" + "\n".join(lines))


@dp.message(Command("nationalteams"), db_enabled)
async def cmd_nationalteams(message: Message):
    rows = await db.run(db.list_nations_with_manager)
    if not rows:
        return await message.answer("🌍 Сборных пока нет.")
    lines = [f"{i}. {r['country']} — менеджер: {who(r['manager_nick'], r['manager_username'], r['manager_tg_id'])}"
             for i, r in enumerate(rows, 1)]
    await reply_long(message, "🌍 Сборные:\n\n" + "\n".join(lines))


@dp.message(Command("cancel"), db_enabled)
async def cmd_cancel(message: Message, state: FSMContext, bot: Bot):
    had_state = await state.get_state() is not None
    await state.clear()
    text = "✅ Отменено. Введённый текст сброшен." if had_state else "Нечего отменять."
    kb = main_menu(bot.id) if message.chat.type == "private" else None
    await message.answer(text, reply_markup=kb)


@dp.message(Command("nick"), db_enabled)
async def cmd_nick(message: Message, command: CommandObject):
    nick = (command.args or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", nick):
        return await message.answer(
            "Укажите ник Roblox после команды, например:\n/nick RobloxНик\n"
            "(3–20 символов: латиница, цифры, нижнее подчёркивание)"
        )
    status = await db.run(db.set_roblox_nick, message.from_user.id, message.from_user.username, nick)
    if status == "taken":
        return await message.answer("⛔ Этот ник уже занят другим игроком. Если это ваш ник, напишите админам.")
    await message.answer(f"✅ Ник Roblox сохранён: {nick}")


# ---------- Роли: клубы, сборные, тренеры (7 бот) ----------
NICK_RE = r"[A-Za-z0-9_]{3,20}"
TACTICS_RE = r"\d(?:-\d){1,4}(?: .{1,80})?"


def pos_rank(position) -> int:
    return POSITIONS.index(position) if position in POSITIONS else len(POSITIONS)


def parse_position(text: str):
    """'цз' -> 'ЦЗ' (только позиции из списка кнопок) или None."""
    value = (text or "").strip().upper()
    return value if value in POSITIONS else None


async def find_by_nick_arg(message: Message, nick: str):
    """Ищет игрока по нику Roblox; сам пишет ошибку и возвращает None, если не нашёл."""
    if not re.fullmatch(NICK_RE, nick or ""):
        await message.answer("Укажите ник Roblox: 3–20 символов (латиница, цифры, _).")
        return None
    player = await db.run(db.find_player_by_nick, nick)
    if not player:
        await message.answer(
            "Игрок с таким ником не найден в базе. Пусть откроет бота, нажмёт /start и укажет ник: /nick RobloxНик"
        )
    return player


def squad_lines(rows, club_owner_id=None) -> str:
    rows = sorted(rows, key=lambda r: (pos_rank(r["position"]), (r["roblox_nick"] or "").lower()))
    lines = []
    for i, r in enumerate(rows, 1):
        mark = ("👑 " if r["tg_id"] == club_owner_id else "") + ("🎓 " if r["role"] == "coach" else "")
        pos = r["position"] or "—"
        lines.append(f"{i}. {mark}{who(r['roblox_nick'], r['username'], r['tg_id'])} — {pos}")
    return "\n".join(lines)


async def squad_text(club_name: str) -> str:
    club = await db.run(db.get_club_by_name, club_name)
    if not club:
        return "Клуб не найден."
    rows = await db.run(db.club_members, club["name"])
    if not rows:
        return f"🏟 {club['name']}\n\nВ составе пока никого."
    return f"🏟 Состав клуба {club['name']}:\n\n" + squad_lines(rows, club["owner_tg_id"])


async def my_club_name(tg_id: int):
    """Клуб человека: тот, где он ВЛД, иначе клуб из профиля игрока."""
    club = await db.run(db.club_of_owner, tg_id)
    if club:
        return club["name"]
    player = await db.run(db.get_player, tg_id)
    return player["club"] if player and player["club"] else None


async def tactics_text(club_name: str) -> str:
    row = await db.run(db.get_tactics, club_name)
    if not row:
        return f"📐 У клуба {club_name} тактика ещё не задана."
    return f"📐 Тактика {club_name}: {row['scheme']}"


def invite_kb(club_id: int, vld_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Согласен", callback_data=f"sign:y:{club_id}:{vld_id}"),
        InlineKeyboardButton(text="❌ Отказаться", callback_data=f"sign:n:{club_id}:{vld_id}"),
    ]])


@dp.message(Command("sign"), db_enabled)
async def cmd_sign(message: Message, command: CommandObject, bot: Bot):
    me = message.from_user
    club = await db.run(db.club_of_owner, me.id)
    if not club:
        return await message.answer("⛔ Команда доступна только ВЛД клуба.")
    player = await find_by_nick_arg(message, (command.args or "").strip())
    if not player:
        return
    if player["tg_id"] == me.id:
        return await message.answer("Нельзя пригласить самого себя.")
    current = player["club"]
    if current and current.lower() == club["name"].lower():
        return await message.answer("Этот игрок уже в вашем клубе.")
    if current:
        return await message.answer(f"Этот игрок уже в клубе «{current}». Сначала ему нужно уйти оттуда.")
    try:
        await bot.send_message(
            player["tg_id"],
            f"📨 Тебя зовут в клуб «{club['name']}»!\nПриглашает: {who(None, me.username, me.id)}",
            reply_markup=invite_kb(club["id"], me.id),
        )
    except Exception:
        return await message.answer(
            "Не удалось написать игроку: он ещё не запускал бота. Пусть откроет бота и нажмёт /start."
        )
    await message.answer(f"📨 Приглашение отправлено игроку {player['roblox_nick']}. Ждём ответа.")


@dp.callback_query(F.data.startswith("sign:"), db_enabled)
async def sign_answer(call: CallbackQuery, bot: Bot):
    try:
        _, answer, club_id, vld_id = call.data.split(":")
        club_id, vld_id = int(club_id), int(vld_id)
    except ValueError:
        return await call.answer("Приглашение повреждено.", show_alert=True)
    club = await db.run(db.get_club_by_id, club_id)

    async def finish(text: str):
        try:
            await safe_edit(call.message, text)
        except Exception:
            await bot.send_message(call.from_user.id, text)

    if not club or club["owner_tg_id"] != vld_id:
        await call.answer()
        return await finish("Приглашение устарело.")
    player = await db.run(db.upsert_player, call.from_user.id, call.from_user.username)
    nick = player["roblox_nick"] or who(None, call.from_user.username, call.from_user.id)
    await call.answer()
    if answer == "n":
        await finish(f"Вы отказались от приглашения в «{club['name']}».")
        notice = f"❌ {nick} отказался от приглашения в «{club['name']}»."
    else:
        if player["club"]:
            return await finish(f"Вы уже состоите в клубе «{player['club']}».")
        await db.run(db.set_player_club, call.from_user.id, club["name"])
        await finish(f"✅ Вы вступили в клуб «{club['name']}»!")
        notice = f"✅ {nick} принял приглашение и вступил в «{club['name']}»."
    try:
        await bot.send_message(vld_id, notice)
    except Exception:
        logging.warning("Не удалось сообщить ВЛД %s об ответе на приглашение", vld_id)


@dp.message(Command("insign"), db_enabled)
async def cmd_insign(message: Message, command: CommandObject, bot: Bot):
    club = await db.run(db.club_of_owner, message.from_user.id)
    if not club:
        return await message.answer("⛔ Команда доступна только ВЛД клуба.")
    player = await find_by_nick_arg(message, (command.args or "").strip())
    if not player:
        return
    if not player["club"] or player["club"].lower() != club["name"].lower():
        return await message.answer("Этого игрока нет в вашем клубе.")
    await db.run(db.set_player_club, player["tg_id"], None)
    await message.answer(f"🚪 {player['roblox_nick']} удалён из клуба «{club['name']}».")
    try:
        await bot.send_message(player["tg_id"], f"🚪 Вы больше не состоите в клубе «{club['name']}».")
    except Exception:
        pass


@dp.message(Command("nation"), db_enabled)
async def cmd_nation(message: Message, command: CommandObject):
    me = message.from_user
    await db.run(db.upsert_player, me.id, me.username)
    arg = (command.args or "").strip()
    if not arg:
        rows = await db.run(db.list_nations)
        names = ", ".join(r["country"] for r in rows) or "пока нет"
        return await message.answer(f"Укажите свою страну: /nation Страна\nДоступные сборные: {names}")
    nation = await db.run(db.get_nation_by_name, arg)
    if not nation:
        return await message.answer("Такой сборной нет. Список: /nationalteams")
    await db.run(db.set_player_nation, me.id, nation["country"])
    await message.answer(f"🌍 Ваша страна: {nation['country']}")


@dp.message(Command("nationplayers"), db_enabled)
async def cmd_nationplayers(message: Message):
    nation = await db.run(db.nation_of_manager, message.from_user.id)
    if not nation:
        return await message.answer("⛔ Команда доступна только менеджеру сборной.")
    rows = await db.run(db.players_of_nation, nation["country"])
    if not rows:
        return await message.answer(f"🌍 Игроков из {nation['country']} пока нет.")
    lines = [
        f"{i}. {'✅ ' if r['called_up'] else ''}{who(r['roblox_nick'], r['username'], r['tg_id'])} — {r['position'] or '—'}"
        for i, r in enumerate(rows, 1)
    ]
    await reply_long(message, f"🌍 Игроки {nation['country']} (✅ вызваны в сборную):\n\n" + "\n".join(lines))


@dp.message(Command("callup"), db_enabled)
async def cmd_callup(message: Message, command: CommandObject, bot: Bot):
    nation = await db.run(db.nation_of_manager, message.from_user.id)
    if not nation:
        return await message.answer("⛔ Команда доступна только менеджеру сборной.")
    player = await find_by_nick_arg(message, (command.args or "").strip())
    if not player:
        return
    status = await db.run(db.add_callup, player["tg_id"], nation["country"])
    if status == "already":
        return await message.answer("Этот игрок уже в вашей сборной.")
    if status != "ok":
        return await message.answer(f"Этот игрок уже вызван в сборную «{status}».")
    await message.answer(f"📣 {player['roblox_nick']} вызван в сборную {nation['country']}.")
    try:
        await bot.send_message(player["tg_id"], f"📣 Вас вызвали в сборную {nation['country']}!")
    except Exception:
        await message.answer("Игроку не удалось написать (он не запускал бота), но в сборную он добавлен.")


@dp.message(Command("mysquad"), db_enabled)
async def cmd_mysquad(message: Message):
    nation = await db.run(db.nation_of_manager, message.from_user.id)
    if not nation:
        return await message.answer("⛔ Команда доступна только менеджеру сборной.")
    rows = await db.run(db.nation_squad, nation["country"])
    if not rows:
        return await message.answer(f"🌍 В сборной {nation['country']} пока никого. Вызвать: /callup RobloxНик")
    await reply_long(message, f"🌍 Сборная {nation['country']}:\n\n" + squad_lines(rows))


@dp.message(Command("setcoach", "delcoach"), db_enabled)
async def cmd_setcoach(message: Message, command: CommandObject):
    club = await db.run(db.club_of_owner, message.from_user.id)
    if not club:
        return await message.answer("⛔ Команда доступна только ВЛД клуба.")
    player = await find_by_nick_arg(message, (command.args or "").strip())
    if not player:
        return
    if not player["club"] or player["club"].lower() != club["name"].lower():
        return await message.answer("Этот игрок не состоит в вашем клубе.")
    role = "coach" if command.command == "setcoach" else "player"
    await db.run(db.set_role, player["tg_id"], role)
    await message.answer(
        f"🎓 {player['roblox_nick']} назначен тренером." if role == "coach" else f"{player['roblox_nick']} больше не тренер."
    )


@dp.message(Command("pos"), db_enabled)
async def cmd_pos(message: Message, command: CommandObject):
    me = message.from_user
    parts = (command.args or "").split()
    help_text = "Укажите позицию: /pos ЦЗ\nДоступные: " + ", ".join(POSITIONS)
    if len(parts) == 1:
        position = parse_position(parts[0])
        if not position:
            return await message.answer(help_text)
        await db.run(db.upsert_player, me.id, me.username)
        await db.run(db.set_position, me.id, position)
        return await message.answer(f"📍 Ваша позиция: {position}")
    if len(parts) == 2:  # тренер или ВЛД ставит позицию игроку клуба: /pos Ник ЦЗ
        player = await find_by_nick_arg(message, parts[0])
        if not player:
            return
        position = parse_position(parts[1])
        if not position:
            return await message.answer(help_text)
        if not player["club"] or not await db.run(db.can_manage_club, me.id, player["club"]):
            return await message.answer("⛔ Ставить позицию другому игроку может ВЛД или тренер его клуба.")
        await db.run(db.set_position, player["tg_id"], position)
        return await message.answer(f"📍 {player['roblox_nick']}: позиция {position}")
    await message.answer(help_text + "\nИли для игрока клуба: /pos Ник ЦЗ")


@dp.message(Command("squad"), db_enabled)
async def cmd_squad(message: Message, command: CommandObject):
    arg = (command.args or "").strip()
    club_name = arg or await my_club_name(message.from_user.id)
    if not club_name:
        return await message.answer("Вы не состоите в клубе. Посмотреть чужой состав: /squad Название клуба")
    await reply_long(message, await squad_text(club_name))


@dp.message(Command("tactics"), db_enabled)
async def cmd_tactics(message: Message, command: CommandObject):
    me = message.from_user
    club_name = await my_club_name(me.id)
    if not club_name:
        return await message.answer("Вы не состоите в клубе.")
    scheme = (command.args or "").strip()
    if not scheme:
        return await message.answer(await tactics_text(club_name) + "\n\nИзменить (ВЛД или тренер): /tactics 4-3-3")
    if not await db.run(db.can_manage_club, me.id, club_name):
        return await message.answer("⛔ Тактику меняет только ВЛД или тренер клуба.")
    if not re.fullmatch(TACTICS_RE, scheme, re.S):
        return await message.answer("Укажите схему, например: /tactics 4-3-3 (можно добавить короткое пояснение после пробела).")
    await db.run(db.save_tactics, club_name, scheme, me.id)
    await message.answer(f"✅ Тактика клуба {club_name} сохранена: {scheme}")


def coach_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📋 Состав клуба", callback_data="coach:squad")],
        [InlineKeyboardButton(text="📐 Тактика", callback_data="coach:tactics")],
        [InlineKeyboardButton(text="ℹ️ Команды тренера", callback_data="coach:help")],
    ])


COACH_HELP = (
    "ℹ️ Команды тренера и ВЛД:\n"
    "/pos Ник ЦЗ — позиция игрока клуба\n"
    "/tactics 4-3-3 — сохранить тактику\n"
    "/squad — состав клуба\n"
    "ВЛД дополнительно:\n"
    "/sign Ник — пригласить игрока\n"
    "/insign Ник — убрать из клуба\n"
    "/setcoach Ник, /delcoach Ник — назначить или снять тренера"
)


@dp.message(Command("coach"), db_enabled)
async def cmd_coach(message: Message):
    club_name = await my_club_name(message.from_user.id)
    if not club_name or not await db.run(db.can_manage_club, message.from_user.id, club_name):
        return await message.answer("⛔ Меню доступно тренеру или ВЛД клуба.")
    await message.answer(f"🎓 Меню тренера: {club_name}", reply_markup=coach_menu())


@dp.callback_query(F.data.startswith("coach:"), db_enabled)
async def coach_buttons(call: CallbackQuery):
    club_name = await my_club_name(call.from_user.id)
    if not club_name or not await db.run(db.can_manage_club, call.from_user.id, club_name):
        return await call.answer("⛔ Нет доступа", show_alert=True)
    await call.answer()
    action = call.data.split(":", 1)[1]
    if action == "squad":
        text = await squad_text(club_name)
    elif action == "tactics":
        text = await tactics_text(club_name) + "\n\nИзменить: /tactics 4-3-3"
    else:
        text = COACH_HELP
    for part in split_text(text):
        await call.message.answer(part)


# ---------- Команды владельца бота: назначение ВЛД и менеджеров (7 бот) ----------
TITLE_RE = r"[\w\- ]{2,40}"  # название клуба или страны


def is_bot_owner(bot: Bot, user_id: int) -> bool:
    return user_id in (CONFIGS[bot.id].get("owners") or [])


async def split_nick_title(message: Message, args: str, usage: str):
    """'Ник Название из нескольких слов' -> (игрок, название). При ошибке сам отвечает и возвращает None."""
    parts = (args or "").split(None, 1)
    if len(parts) < 2:
        await message.answer(usage)
        return None
    nick, title = parts[0], " ".join(parts[1].split())
    if not re.fullmatch(TITLE_RE, title):
        await message.answer("Название: 2–40 символов (буквы, цифры, пробел, дефис).")
        return None
    player = await find_by_nick_arg(message, nick)
    if not player:
        return None
    return player, title


@dp.message(Command("newclubs"), db_enabled)
async def cmd_newclubs(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    parsed = await split_nick_title(message, command.args, "Формат: /newclubs RobloxНик Название клуба")
    if not parsed:
        return
    player, title = parsed
    other = await db.run(db.club_of_owner, player["tg_id"])
    if other and other["name"].lower() != title.lower():
        return await message.answer(f"Этот игрок уже ВЛД клуба «{other['name']}».")
    name, status, old_owner = await db.run(db.assign_club_owner, title, player["tg_id"])
    note = ""
    if not player["club"]:
        await db.run(db.set_player_club, player["tg_id"], name)
    elif player["club"].lower() != name.lower():
        note = f"\n⚠️ Сейчас игрок числится в клубе «{player['club']}» (выйти можно через /insign у его ВЛД)."
    verb = "создан, ВЛД назначен" if status == "created" else "теперь у него новый ВЛД"
    await message.answer(f"🏟 Клуб «{name}»: {verb} — {player['roblox_nick']}.{note}")
    try:
        await bot.send_message(player["tg_id"], f"👑 Вас назначили ВЛД клуба «{name}». Команды: /coach")
    except Exception:
        await message.answer("Игроку не удалось написать (он не запускал бота), но назначение сохранено.")


@dp.message(Command("newnational"), db_enabled)
async def cmd_newnational(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    parsed = await split_nick_title(message, command.args, "Формат: /newnational RobloxНик Страна")
    if not parsed:
        return
    player, title = parsed
    other = await db.run(db.nation_of_manager, player["tg_id"])
    if other and other["country"].lower() != title.lower():
        return await message.answer(f"Этот игрок уже менеджер сборной «{other['country']}».")
    country, status, old_manager = await db.run(db.assign_nation_manager, title, player["tg_id"])
    if not player["nation"]:
        await db.run(db.set_player_nation, player["tg_id"], country)
    verb = "создана, менеджер назначен" if status == "created" else "теперь у неё новый менеджер"
    await message.answer(f"🌍 Сборная «{country}»: {verb} — {player['roblox_nick']}.")
    try:
        await bot.send_message(
            player["tg_id"], f"🌍 Вас назначили менеджером сборной «{country}». Команды: /nationplayers, /callup, /mysquad"
        )
    except Exception:
        await message.answer("Игроку не удалось написать (он не запускал бота), но назначение сохранено.")


# ---------- Профиль, статистика, ставки (7 бот) ----------
class BetForm(StatesGroup):
    amount = State()


def menu_back_kb(extra=None) -> InlineKeyboardMarkup:
    rows = list(extra or [])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "menu_profile", db_enabled)
async def show_profile(call: CallbackQuery):
    me = call.from_user
    await call.answer()
    p = await db.run(db.upsert_player, me.id, me.username)
    called = await db.run(db.player_callup, me.id)
    goals = await db.run(db.player_goals, me.id)
    nation = p["nation"] or "не указана"
    if called:
        nation += f" (вызван в сборную {called})"
    text = (
        "👤 Профиль\n\n"
        f"🎮 Ник Roblox: {p['roblox_nick'] or 'не указан (команда /nick)'}\n"
        f"📍 Позиция: {p['position'] or 'не указана (команда /pos)'}\n"
        f"🏟 Клуб: {p['club'] or 'нет'}\n"
        f"🌍 Сборная: {nation}\n"
        f"⭐ Рейтинг: {p['rating']}\n"
        f"⚽ Голы: {goals}\n"
        f"💰 Баланс: {p['balance']}"
    )
    await safe_edit(call.message, text, reply_markup=menu_back_kb())


def stats_leagues_kb(leagues) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text="🌐 Все лиги", callback_data="stats_lg:0")]]
    rows += [[InlineKeyboardButton(text=l["name"][:40], callback_data=f"stats_lg:{l['id']}")] for l in leagues]
    return menu_back_kb(rows)


@dp.callback_query(F.data == "menu_stats", db_enabled)
async def show_stats_menu(call: CallbackQuery):
    await call.answer()
    leagues = await db.run(db.list_leagues)
    if not leagues:
        return await safe_edit(call.message, "📊 Статистики пока нет: лиги ещё не добавлены.", reply_markup=menu_back_kb())
    await safe_edit(call.message, "📊 Статистика. Выберите лигу:", reply_markup=stats_leagues_kb(leagues))


@dp.callback_query(F.data.startswith("stats_lg:"), db_enabled)
async def show_league_stats(call: CallbackQuery):
    try:
        league_id = int(call.data.split(":", 1)[1])
    except ValueError:
        return await call.answer()
    await call.answer()
    if league_id:
        league = await db.run(db.get_league, league_id)
        if not league:
            return await safe_edit(call.message, "Лига не найдена.", reply_markup=menu_back_kb())
        title = league["name"]
    else:
        title = "Все лиги"
    mine = await db.run(db.player_goals, call.from_user.id, league_id)
    top = await db.run(db.top_scorers, league_id, 5)
    lines = [f"{i}. {who(r['roblox_nick'], r['username'], r['tg_id'])} — {r['goals']}" for i, r in enumerate(top, 1)]
    text = (
        f"📊 Статистика: {title}\n\n"
        f"👤 Ваши голы: {mine}\n\n"
        "🥇 Топ-5 бомбардиров:\n" + ("\n".join(lines) if lines else "пока никого")
    )
    leagues = await db.run(db.list_leagues)
    await safe_edit(call.message, text, reply_markup=stats_leagues_kb(leagues))


OUTCOME_NAMES = {"1": "П1", "X": "Х", "2": "П2"}


def match_title(m) -> str:
    return f"{m['team1']} — {m['team2']}"


@dp.callback_query(F.data == "menu_bets", db_enabled)
async def show_bets_menu(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.answer()
    p = await db.run(db.upsert_player, call.from_user.id, call.from_user.username)
    matches = await db.run(db.list_open_matches, 10)
    rows = [[InlineKeyboardButton(text=f"⚽ {match_title(m)}"[:60], callback_data=f"bet_m:{m['id']}")] for m in matches]
    rows.append([InlineKeyboardButton(text="🧾 Мои ставки", callback_data="bet_my")])
    text = f"🎰 Ставки\n💰 Баланс: {p['balance']}\n\n" + ("Открытые матчи:" if matches else "Открытых матчей пока нет.")
    await safe_edit(call.message, text, reply_markup=menu_back_kb(rows))


@dp.callback_query(F.data.startswith("bet_m:"), db_enabled)
async def bet_choose_match(call: CallbackQuery):
    try:
        match_id = int(call.data.split(":", 1)[1])
    except ValueError:
        return await call.answer()
    m = await db.run(db.get_match, match_id)
    if not m or m["status"] != "open":
        return await call.answer("Приём ставок на этот матч закрыт.", show_alert=True)
    await call.answer()
    rows = [[
        InlineKeyboardButton(text=f"П1 ({m['odds1']:g})", callback_data=f"bet_o:{m['id']}:1"),
        InlineKeyboardButton(text=f"Х ({m['oddsx']:g})", callback_data=f"bet_o:{m['id']}:X"),
        InlineKeyboardButton(text=f"П2 ({m['odds2']:g})", callback_data=f"bet_o:{m['id']}:2"),
    ], [InlineKeyboardButton(text="⬅️ К матчам", callback_data="menu_bets")]]
    await safe_edit(call.message, 
        f"🎰 {match_title(m)}\n{m['league']}\n\nВыберите исход (в скобках коэффициент):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@dp.callback_query(F.data.startswith("bet_o:"), db_enabled)
async def bet_choose_outcome(call: CallbackQuery, state: FSMContext):
    try:
        _, match_id, outcome = call.data.split(":")
        match_id = int(match_id)
    except ValueError:
        return await call.answer()
    m = await db.run(db.get_match, match_id)
    if not m or m["status"] != "open" or outcome not in OUTCOME_NAMES:
        return await call.answer("Приём ставок на этот матч закрыт.", show_alert=True)
    p = await db.run(db.upsert_player, call.from_user.id, call.from_user.username)
    await call.answer()
    await state.set_state(BetForm.amount)
    await state.update_data(bet_match=match_id, bet_outcome=outcome)
    odds = {"1": m["odds1"], "X": m["oddsx"], "2": m["odds2"]}[outcome]
    await safe_edit(call.message, 
        f"🎰 {match_title(m)}\nИсход: {OUTCOME_NAMES[outcome]} (коэффициент {odds:g})\n\n"
        f"💰 Ваш баланс: {p['balance']}\nВведите сумму ставки числом (отмена: /cancel):"
    )


@dp.message(BetForm.amount, F.text)
async def bet_amount(message: Message, state: FSMContext, bot: Bot):
    if not CONFIGS[bot.id].get("use_db") or db is None:
        return
    raw = (message.text or "").strip().replace(" ", "")
    if not re.fullmatch(r"\d{1,9}", raw) or int(raw) <= 0:
        return await message.answer("Введите сумму целым положительным числом (отмена: /cancel).")
    data = await state.get_data()
    result = await db.run(db.place_bet, message.from_user.id, data.get("bet_match", 0), data.get("bet_outcome", ""), int(raw))
    kb = menu_back_kb([[InlineKeyboardButton(text="🎰 К матчам", callback_data="menu_bets")]])
    if result[0] == "no_funds":
        return await message.answer(f"Недостаточно средств. Ваш баланс: {result[1]}. Введите меньшую сумму (отмена: /cancel).")
    await state.clear()
    if result[0] == "ok":
        m = await db.run(db.get_match, data["bet_match"])
        return await message.answer(
            f"✅ Ставка принята: {match_title(m)}, {OUTCOME_NAMES[data['bet_outcome']]}, сумма {raw}.\n"
            f"💰 Баланс: {result[2]}", reply_markup=kb,
        )
    if result[0] == "closed":
        return await message.answer("Приём ставок на этот матч уже закрыт.", reply_markup=kb)
    await message.answer("Не удалось принять ставку. Попробуйте снова через меню.", reply_markup=kb)


@dp.callback_query(F.data == "bet_my", db_enabled)
async def my_bets_list(call: CallbackQuery):
    await call.answer()
    bets = await db.run(db.my_bets, call.from_user.id, 10)
    icons = {"pending": "⏳", "won": "✅", "lost": "❌"}
    lines = [
        f"{icons.get(b['status'], '•')} {b['team1']} — {b['team2']}: {OUTCOME_NAMES[b['outcome']]} "
        f"× {b['odds']:g}, ставка {b['amount']}"
        for b in bets
    ]
    text = "🧾 Мои ставки (последние 10):\n\n" + ("\n".join(lines) if lines else "ставок пока нет")
    await safe_edit(call.message, text, reply_markup=menu_back_kb([[InlineKeyboardButton(text="🎰 К матчам", callback_data="menu_bets")]]))


# ----- команды владельца для статистики и матчей -----
def parse_bar(args: str) -> list:
    return [x.strip() for x in (args or "").split("|")]


@dp.message(Command("newmatch"), db_enabled)
async def cmd_newmatch(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    usage = "Формат: /newmatch Лига | Команда1 | Команда2\nС коэффициентами: /newmatch Лига | К1 | К2 | 1.8 3.2 4.0"
    parts = parse_bar(command.args)
    if len(parts) not in (3, 4) or not all(re.fullmatch(TITLE_RE, x) for x in parts[:3]):
        return await message.answer(usage)
    odds = (2.0, 3.0, 2.0)
    if len(parts) == 4:
        try:
            odds = tuple(float(x.replace(",", ".")) for x in parts[3].split())
            assert len(odds) == 3 and all(1.01 <= x <= 100 for x in odds)
        except (ValueError, AssertionError):
            return await message.answer("Коэффициенты: три числа от 1.01 до 100 через пробел, например 1.8 3.2 4.0")
    match_id = await db.run(db.create_match, parts[0], parts[1], parts[2], *odds)
    await message.answer(
        f"✅ Матч #{match_id} создан: {parts[1]} — {parts[2]} ({parts[0]}). П1 {odds[0]:g} / Х {odds[1]:g} / П2 {odds[2]:g}\n"
        f"Закрыть приём ставок: /closematch {match_id}\nЗавершить: /result {match_id} 1 (или X, 2)"
    )


@dp.message(Command("closematch"), db_enabled)
async def cmd_closematch(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    arg = (command.args or "").strip()
    if not arg.isdigit():
        return await message.answer("Формат: /closematch ID матча")
    ok = await db.run(db.close_match, int(arg))
    await message.answer("🔒 Приём ставок закрыт." if ok else "Матч не найден или уже не открыт.")


RESULT_ALIASES = {"1": "1", "п1": "1", "x": "X", "х": "X", "ничья": "X", "2": "2", "п2": "2"}


@dp.message(Command("result"), db_enabled)
async def cmd_result(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    parts = (command.args or "").split()
    result = RESULT_ALIASES.get(parts[1].lower()) if len(parts) == 2 else None
    if len(parts) != 2 or not parts[0].isdigit() or not result:
        return await message.answer("Формат: /result ID исход, где исход 1, X или 2. Например: /result 5 1")
    m = await db.run(db.get_match, int(parts[0]))
    settled = await db.run(db.settle_match, int(parts[0]), result)
    if settled is None:
        return await message.answer("Матч не найден или уже завершён.")
    winners = sum(1 for x in settled if x[3])
    paid = sum(x[4] for x in settled)
    await message.answer(
        f"🏁 Матч #{parts[0]} завершён, исход {OUTCOME_NAMES[result]}.\n"
        f"Ставок: {len(settled)}, выиграло: {winners}, выплачено: {paid}."
    )
    for tg_id, amount, odds, won, payout in settled:
        text = (
            f"🏁 {match_title(m)}: исход {OUTCOME_NAMES[result]}.\n"
            + (f"✅ Ваша ставка {amount} выиграла! Начислено: {payout}." if won else f"❌ Ваша ставка {amount} не сыграла.")
        )
        try:
            await bot.send_message(tg_id, text)
        except Exception:
            pass


@dp.message(Command("goal"), db_enabled)
async def cmd_goal(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    usage = "Формат: /goal RobloxНик количество Лига\nНапример: /goal Nick 2 Премьер-лига (минус убавляет: -1)"
    parts = (command.args or "").split(None, 2)
    if len(parts) != 3 or not re.fullmatch(r"-?\d{1,3}", parts[1]) or not re.fullmatch(TITLE_RE, " ".join(parts[2].split())):
        return await message.answer(usage)
    player = await find_by_nick_arg(message, parts[0])
    if not player:
        return
    league_id = await db.run(db.ensure_league, " ".join(parts[2].split()))
    await db.run(db.add_goals, player["tg_id"], league_id, int(parts[1]))
    total = await db.run(db.player_goals, player["tg_id"], league_id)
    await message.answer(f"⚽ {player['roblox_nick']}: голов в лиге «{' '.join(parts[2].split())}» теперь {total}.")


@dp.message(Command("rating"), db_enabled)
async def cmd_rating(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    parts = (command.args or "").split()
    if len(parts) != 2 or not re.fullmatch(r"\d{1,4}", parts[1]):
        return await message.answer("Формат: /rating RobloxНик число (0–9999). Например: /rating Nick 85")
    player = await find_by_nick_arg(message, parts[0])
    if not player:
        return
    await db.run(db.set_rating, player["tg_id"], int(parts[1]))
    await message.answer(f"⭐ Рейтинг {player['roblox_nick']}: {parts[1]}")


# ---------- Команды в группе админов: варны и регистрация админов ----------
WARN_LIMIT = 6   # столько варнов, и админа снимают (по умолчанию)


def warn_limit(bot_id: int) -> int:
    return int(CONFIGS.get(bot_id, {}).get("warn_limit", WARN_LIMIT))


WARNS_FILE = "/data/warns.json" if os.path.isdir("/data") else "warns.json"
ADMIN_STATS_FILE = "/data/admin_message_stats.json" if os.path.isdir("/data") else "admin_message_stats.json"
# Права, которые получает новый админ канала
# Только публикация постов: без удаления/изменения чужих постов, без блокировки и добавления людей
ADMIN_RIGHTS = dict(
    can_manage_chat=False, can_post_messages=True, can_edit_messages=False,
    can_delete_messages=False, can_invite_users=False, can_restrict_members=False,
    can_change_info=False, can_promote_members=False, can_manage_video_chats=False,
)
# Все права выключены: так бот снимает человека с админки канала
NO_RIGHTS = dict(
    can_manage_chat=False, can_post_messages=False, can_edit_messages=False,
    can_delete_messages=False, can_invite_users=False, can_change_info=False,
    can_promote_members=False, can_manage_video_chats=False,
)
COMMANDS = {
    "варн": "warn", "warn": "warn",
    "-варн": "unwarn", "снятьварн": "unwarn", "снять-варн": "unwarn", "unwarn": "unwarn",
    "варны": "warns", "warns": "warns",
    "регадмин": "regadmin", "regadmin": "regadmin",
    "разадмин": "unadmin", "снятьадм": "unadmin", "unadmin": "unadmin", "removeadmin": "unadmin",
    "бан": "ban", "unban": "unban",
    "мут": "mute", "mute": "mute", "мьют": "mute",
    "размут": "unmute", "unmute": "unmute", "мьют-": "unmute", "снятьмут": "unmute",
}


def load_warns() -> dict:
    return load_json(WARNS_FILE)


WARNS = load_warns()


def save_warns():
    try:
        atomic_dump(WARNS_FILE, WARNS)
    except Exception:
        logging.exception("Не удалось сохранить варны")


def parse_command(text):
    """'/варн 123 причина' -> ('warn', '123 причина'). Не наша команда -> None."""
    if not text or not text.startswith("/"):
        return None
    m = re.match(r"^/(\S+)\s*(.*)$", text, re.S)
    if not m:
        return None
    action = COMMANDS.get(m.group(1).split("@")[0].lower())
    return (action, m.group(2).strip()) if action else None


def is_group_command(message: Message) -> bool:
    return message.chat.type in ("group", "supergroup") and parse_command(message.text) is not None


def find_target(message: Message, rest: str):
    """Кого касается команда: автор сообщения, на которое ответили, или ID в тексте."""
    reply = message.reply_to_message
    if reply and reply.from_user and not reply.from_user.is_bot:
        return reply.from_user.id, reply.from_user.full_name, rest
    m = re.match(r"^(\d{5,})\s*(.*)$", rest, re.S)
    if m:
        return int(m.group(1)), f"ID {m.group(1)}", m.group(2)
    return None


USERNAMES_FILE = "/data/usernames.json" if os.path.isdir("/data") else "usernames.json"
USERNAMES = load_json(USERNAMES_FILE)  # {id бота: {юзернейм в нижнем регистре: {"id": .., "name": ..}}}


def remember_user(bot_id: int, user) -> None:
    """Запоминает юзернейм -> ID каждого, кого бот видел (Telegram не даёт боту искать людей по @юзу)."""
    if not user or getattr(user, "is_bot", False) or not getattr(user, "username", None):
        return
    book = USERNAMES.setdefault(str(bot_id), {})
    value = {"id": user.id, "name": user.full_name}
    key = user.username.lower()
    if book.get(key) != value:
        book[key] = value
        try:
            atomic_dump(USERNAMES_FILE, USERNAMES)
        except Exception:
            logging.exception("Не удалось сохранить юзернеймы")


import contextvars
CURRENT_BOT_ID = contextvars.ContextVar("current_bot_id", default=None)
CURRENT_USER_ID = contextvars.ContextVar("current_user_id", default=None)


class UserTrackMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        try:
            bot = data.get("bot")
            user = getattr(event, "from_user", None)
            if bot:
                CURRENT_BOT_ID.set(bot.id)
                CURRENT_USER_ID.set(getattr(user, "id", None))
                await bind_pending_owner(bot, user)
                chat = getattr(event, "chat", None) or getattr(getattr(event, "message", None), "chat", None)
                if user and not getattr(user, "is_bot", False) and getattr(chat, "type", None) == "private":
                    remember_private_user(bot.id, user.id)
                remember_user(bot.id, user)
                reply = getattr(event, "reply_to_message", None)
                if reply:
                    remember_user(bot.id, getattr(reply, "from_user", None))
        except Exception:
            logging.debug("не удалось запомнить юзернейм", exc_info=True)
        return await handler(event, data)


async def lookup_username(bot: Bot, username: str):
    """(id, имя) по @юзернейму: из запомненных, затем среди админов группы. Иначе None."""
    key = username.lstrip("@").lower()
    found = USERNAMES.get(str(bot.id), {}).get(key)
    if found:
        return int(found["id"]), found["name"]
    try:
        for a in await bot.get_chat_administrators(CONFIGS[bot.id]["admin_chat"]):
            remember_user(bot.id, a.user)
            if a.user.username and a.user.username.lower() == key:
                return a.user.id, a.user.full_name
    except Exception:
        logging.debug("lookup_username: не удалось получить админов", exc_info=True)
    return None


async def find_target_async(bot: Bot, message: Message, rest: str):
    """Как find_target, но понимает ещё и @юзернейм: /варн @юз причина."""
    target = find_target(message, rest)
    if target:
        return target
    m = re.match(r"^@(\w{3,})\s*(.*)$", rest.strip(), re.S)
    if m:
        found = await lookup_username(bot, m.group(1))
        if found:
            return found[0], found[1], m.group(2)
    return None


# ======================= Реестр сборных (для ботов с "registry": True) =======================
TEAMS_FILE = "/data/teams.json" if os.path.isdir("/data") else "teams.json"
TEAMS = load_json(TEAMS_FILE)  # {id бота: {"teams": {ключ: {...}}, "invites": {id: {...}}}}


def registry_on(event, bot: Bot) -> bool:
    return bool(CONFIGS.get(bot.id, {}).get("registry"))


def reg(bot_id: int) -> dict:
    d = TEAMS.setdefault(str(bot_id), {})
    d.setdefault("teams", {})
    d.setdefault("invites", {})
    return d


def save_teams():
    try:
        atomic_dump(TEAMS_FILE, TEAMS)
    except Exception:
        logging.exception("Не удалось сохранить сборные")


def team_key(name: str) -> str:
    return " ".join((name or "").lower().replace("ё", "е").split())


def team_by_name(bot_id: int, name: str):
    return reg(bot_id)["teams"].get(team_key(name))


def team_of_owner(bot_id: int, uid: int):
    return next((t for t in reg(bot_id)["teams"].values() if t["owner_id"] == uid), None)


def team_of_player(bot_id: int, uid: int):
    return next((t for t in reg(bot_id)["teams"].values() if str(uid) in t["players"]), None)


def person(name: str, username=None) -> str:
    if not name or name == "—":
        return f"@{username}" if username else "не назначен"
    if username and name.lstrip("@").lower() == username.lower():
        return f"@{username}"
    return f"{name} (@{username})" if username else name


async def bind_pending_owner(bot: Bot, user) -> None:
    """Если человека записали владельцем сборной по @юзернейму, а ID ещё не знали — привязываем при первом контакте с ботом."""
    if not CONFIGS.get(bot.id, {}).get("registry") or not getattr(user, "username", None) or getattr(user, "is_bot", False):
        return
    changed = []
    for t in reg(bot.id)["teams"].values():
        if t.get("owner_id") is None and (t.get("owner_username") or "").lower() == user.username.lower():
            t["owner_id"] = user.id
            t["owner_name"] = user.full_name
            changed.append(t)
    if not changed:
        return
    save_teams()
    names = ", ".join(t["name"] for t in changed)
    try:
        await bot.send_message(
            user.id,
            f"🌍 Вы владелец сборной: {names}!\n\nКоманды:\n/callup @юзернейм — вызвать игрока в сборную\n"
            "/nation — состав\n/kick @юзернейм — отчислить игрока",
        )
    except Exception:
        logging.warning("Не удалось написать новому владельцу сборной")


async def resolve_target(bot: Bot, message: Message, text: str):
    """Кого имеет в виду команда: ответ на сообщение, @юзернейм или ID. Возвращает (id, имя, остаток текста) или None."""
    reply = message.reply_to_message
    if reply and reply.from_user and not reply.from_user.is_bot:
        return reply.from_user.id, reply.from_user.full_name, (text or "").strip()
    parts = (text or "").strip().split(None, 1)
    if not parts:
        return None
    head, rest = parts[0], (parts[1] if len(parts) > 1 else "")
    if re.fullmatch(r"@\w{3,}", head):
        found = await lookup_username(bot, head)
        return (found[0], found[1], rest) if found else None
    if re.fullmatch(r"\d{5,}", head):
        return int(head), f"ID {head}", rest
    return None


NOT_FOUND = ("Не нашёл этого человека. Ответьте командой на его сообщение, укажите ID, "
             "либо @юзернейм (бот знает только тех, кто уже писал боту или в группу админов).")


def nation_title(team: dict) -> str:
    return f"{with_flag(team['name'])}"


def team_text(team: dict) -> str:
    owner = person(team.get("owner_name"), team.get("owner_username")) if (team.get("owner_id") or team.get("owner_username")) else "свободна"
    lines = [f"🌍 Сборная {nation_title(team)}", f"👑 Владелец: {owner}" + (f" ({team['club']})" if team.get("club") else "")]
    players = team["players"]
    if players:
        lines.append(f"\n⚔️ Игроки ({len(players)}):")
        for p in players.values():
            lines.append("• " + person(p["name"], p.get("username")) + (f" — {p['pos']}" if p.get("pos") else ""))
    else:
        lines.append("\nИгроков пока нет.")
    return "\n".join(lines)


def teams_overview(bot_id: int) -> str:
    teams = reg(bot_id)["teams"]
    if not teams:
        return "🌍 Сборные пока не созданы."
    lines = ["🌍 Сборные:"]
    for t in sorted(teams.values(), key=lambda x: x["name"].lower()):
        owner = person(t.get("owner_name"), t.get("owner_username")) if (t.get("owner_id") or t.get("owner_username")) else "свободна"
        lines.append(f"{nation_title(t)} — 👑 {owner}" + (f" ({t['club']})" if t.get("club") else "") + f", игроков: {len(t['players'])}")
    return "\n".join(lines)


@dp.message(Command("newnation"), registry_on)
async def cmd_newnation(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Создавать сборные могут только владельцы бота.")
    target = await resolve_target(bot, message, command.args)
    if not target and not (command.args or "").strip():
        return await message.answer("Использование: /newnation @юзернейм Страна\nНапример: /newnation @ivan Испания\nСписком: /regnations и ниже строки «Страна - @юз (клуб)»")
    if not target:
        # человека бот ещё не видел: запишем владельца по @юзернейму, ID привяжется, когда он напишет боту
        head = (command.args or "").split(None, 1)
        if re.fullmatch(r"@\w{3,}", head[0]) and len(head) > 1:
            return await message.answer(await register_nation(bot, head[1].strip(), None, None, head[0].lstrip("@"), None))
        return await message.answer(NOT_FOUND)
    country = target[2].strip()
    if not country:
        return await message.answer("Укажите страну: /newnation @юзернейм Страна")
    uid, name, _ = target
    uname = next((k for k, v in USERNAMES.get(str(bot.id), {}).items() if v["id"] == uid), None)
    other = team_of_owner(bot.id, uid)
    existing = team_by_name(bot.id, country)
    if other and other is not existing:
        return await message.answer(f"{name} уже владелец сборной {other['name']}.")
    data = reg(bot.id)
    team = existing or {"name": country.strip(), "players": {}}
    team.update(owner_id=uid, owner_name=name, owner_username=uname)
    data["teams"][team_key(country)] = team
    save_teams()
    await message.answer(f"✅ Сборная {nation_title(team)}: владелец {person(name, uname)}.")
    try:
        await bot.send_message(
            uid,
            f"🌍 Вас назначили владельцем сборной {team['name']}!\n\n"
            "Команды:\n/callup @юзернейм — вызвать игрока в сборную\n/nation — состав\n/kick @юзернейм — отчислить игрока",
        )
    except Exception:
        await message.answer("ℹ️ Владельцу не удалось написать в лс (он не запускал бота). Пусть нажмёт /start в боте.")


async def register_nation(bot: Bot, country: str, uid, name, uname, club) -> str:
    """Создаёт или обновляет сборную. Владелец: по ID (uid), по @юзернейму (привяжется при первом сообщении боту) или без владельца."""
    country = (country or "").strip()
    if not country:
        return "⚠️ Не указана страна."
    data = reg(bot.id)
    existing = team_by_name(bot.id, country)
    if uid is None and uname:
        found = USERNAMES.get(str(bot.id), {}).get(uname.lower())
        if found:
            uid, name = int(found["id"]), found["name"]
    if uid is None and not uname:
        if existing:
            return f"• {existing['name']}: уже есть"
        data["teams"][team_key(country)] = {"name": country, "players": {}, "owner_id": None,
                                            "owner_name": None, "owner_username": None, "club": club}
        save_teams()
        return f"✅ {with_flag(country)}: создана, владельца нет"
    for t in data["teams"].values():
        if t is existing:
            continue
        same = (uid is not None and t.get("owner_id") == uid) or (
            uname and (t.get("owner_username") or "").lower() == uname.lower())
        if same:
            return f"⚠️ {with_flag(country)}: @{uname or uid} уже владелец сборной {t['name']}"
    team = existing or {"name": country, "players": {}}
    team.update(owner_id=uid, owner_name=name or (f"@{uname}" if uname else None), owner_username=uname)
    if club:
        team["club"] = club
    data["teams"][team_key(country)] = team
    save_teams()
    note = "" if uid is not None else " (ID привяжется, когда он напишет боту)"
    return f"✅ {with_flag(country)}: {person(team['owner_name'], uname)}" + (f" ({club})" if club else "") + note


@dp.message(Command("regnations"), registry_on)
async def cmd_regnations(message: Message, command: CommandObject, bot: Bot):
    """Массовая регистрация: вставьте список «1. Страна - @юз (клуб)» под командой."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владельцы бота.")
    text = command.args or ""
    if not text.strip():
        return await message.answer(
            "Отправьте команду и список в одном сообщении:\n/regnations\n1. Португалия - @юзернейм (Клуб)\n2. Испания - @юзернейм\n3. Германия -"
        )
    results, done = [], 0
    for raw in text.splitlines():
        line = re.sub(r"^\s*\d+\s*[.)]\s*", "", raw).strip()
        parts = re.split(r"\s[-–—](?:\s|$)", line, maxsplit=1)
        if len(parts) < 2:
            continue
        country, rest = parts[0].strip(), parts[1].strip()
        if not country or len(country.split()) > 3 or len(country) > 30 or not country[0].isupper():
            continue
        m_user = re.search(r"@(\w{3,})", rest)
        m_club = re.search(r"\((.*?)\)", rest)
        results.append(await register_nation(bot, country, None, None, m_user.group(1) if m_user else None,
                                             m_club.group(1).strip() if m_club else None))
        done += 1
    if not done:
        return await message.answer("Не нашёл строк вида «Страна - @юз (клуб)».")
    await reply_long(message, f"Обработано строк: {done}\n\n" + "\n".join(results))


@dp.message(Command("delnation"), registry_on)
async def cmd_delnation(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Удалять сборные могут только владельцы бота.")
    team = team_by_name(bot.id, command.args or "")
    if not team:
        return await message.answer("Использование: /delnation Страна (такой сборной нет).")
    data = reg(bot.id)
    data["teams"].pop(team_key(team["name"]), None)
    for inv_id in [i for i, v in data["invites"].items() if team_key(v["team"]) == team_key(team["name"])]:
        data["invites"].pop(inv_id, None)
    save_teams()
    await message.answer(f"🗑 Сборная {team['name']} удалена.")


@dp.message(Command("nations"), registry_on)
async def cmd_nations(message: Message, bot: Bot):
    await message.answer(teams_overview(bot.id))


@dp.message(Command("nation"), registry_on)
async def cmd_nation_reg(message: Message, command: CommandObject, bot: Bot):
    if (command.args or "").strip():
        team = team_by_name(bot.id, command.args)
    else:
        team = team_of_owner(bot.id, message.from_user.id) or team_of_player(bot.id, message.from_user.id)
    if not team:
        return await message.answer("Сборная не найдена. Список сборных: /nations\nСостав: /nation Страна")
    await message.answer(team_text(team))


@dp.callback_query(F.data == "menu_nations")
async def menu_nations(call: CallbackQuery, bot: Bot):
    if not CONFIGS.get(bot.id, {}).get("registry"):
        return await call.answer()
    await call.answer()
    text = teams_overview(bot.id)
    mine = team_of_owner(bot.id, call.from_user.id) or team_of_player(bot.id, call.from_user.id)
    if mine:
        text += "\n\n━━━━━━━━━━\nВаша сборная:\n" + team_text(mine)
    text += "\n\nСостав любой сборной: /nation Страна"
    await safe_edit(call.message, text, reply_markup=back_menu())


@dp.message(Command("callup"), registry_on)
async def cmd_callup_reg(message: Message, command: CommandObject, bot: Bot):
    team = team_of_owner(bot.id, message.from_user.id)
    if not team:
        return await message.answer("⛔ Вызывать игроков может только владелец сборной.")
    target = await resolve_target(bot, message, command.args)
    if not target:
        if not (command.args or "").strip() and not message.reply_to_message:
            return await message.answer("Использование: /callup @юзернейм [позиция]\nМожно ответить командой на сообщение игрока.")
        return await message.answer(NOT_FOUND)
    uid, name, pos = target
    if uid == message.from_user.id:
        return await message.answer("Себя вызывать не нужно 🙂")
    if str(uid) in team["players"]:
        return await message.answer(f"{name} уже в сборной {team['name']}.")
    other = team_of_player(bot.id, uid) or team_of_owner(bot.id, uid)
    if other:
        return await message.answer(f"{name} уже состоит в сборной {other['name']}.")
    data = reg(bot.id)
    for v in data["invites"].values():
        if v["player_id"] == uid and v["status"] == "pending" and team_key(v["team"]) == team_key(team["name"]):
            return await message.answer(f"{name} уже получил вызов от вас, ждём ответа.")
    inv_id = os.urandom(4).hex()
    uname = next((k for k, v in USERNAMES.get(str(bot.id), {}).items() if v["id"] == uid), None)
    data["invites"][inv_id] = {
        "team": team["name"], "owner_id": message.from_user.id, "player_id": uid,
        "player_name": name, "player_username": uname, "pos": pos.strip()[:40], "status": "pending",
    }
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Принять", callback_data=f"inv:y:{inv_id}"),
        InlineKeyboardButton(text="❌ Отказаться", callback_data=f"inv:n:{inv_id}"),
    ]])
    try:
        await bot.send_message(
            uid,
            f"🌍 Вас вызвали в сборную {nation_title(team)}!\n"
            f"👑 Владелец: {person(team['owner_name'], team.get('owner_username'))}"
            + (f"\n📍 Позиция: {pos.strip()[:40]}" if pos.strip() else "")
            + "\n\nПринять вызов?",
            reply_markup=kb,
        )
    except Exception:
        data["invites"].pop(inv_id, None)
        return await message.answer(
            f"❌ Не смог написать {name} в лс: он не запускал бота (или заблокировал его).\n"
            "Пусть откроет бота и нажмёт /start, после этого повторите вызов."
        )
    save_teams()
    await message.answer(f"📨 Вызов отправлен: {name} → сборная {team['name']}. Я сообщу, когда он ответит.")


@dp.callback_query(F.data.startswith("inv:"))
async def invite_answer(call: CallbackQuery, bot: Bot):
    if not CONFIGS.get(bot.id, {}).get("registry"):
        return await call.answer()
    _, action, inv_id = call.data.split(":", 2)
    data = reg(bot.id)
    inv = data["invites"].get(inv_id)
    if not inv or inv["status"] != "pending":
        await call.answer("Этот вызов уже неактуален.", show_alert=True)
        return await safe_edit(call.message, "Этот вызов уже неактуален.")
    if call.from_user.id != inv["player_id"]:
        return await call.answer("Этот вызов не для вас.", show_alert=True)
    team = team_by_name(bot.id, inv["team"])
    if not team:
        inv["status"] = "cancelled"
        save_teams()
        await call.answer()
        return await safe_edit(call.message, "Сборная больше не существует.")
    await call.answer()
    owner_text = None
    if action == "y":
        other = team_of_player(bot.id, call.from_user.id)
        if other and other is not team:
            return await safe_edit(call.message, f"Вы уже состоите в сборной {other['name']}. Сначала покиньте её: /leavenation")
        team["players"][str(call.from_user.id)] = {
            "name": call.from_user.full_name, "username": call.from_user.username, "pos": inv.get("pos", ""),
        }
        inv["status"] = "accepted"
        await safe_edit(call.message, f"✅ Вы приняли вызов! Теперь вы в сборной {nation_title(team)} 🎉")
        owner_text = f"✅ {person(call.from_user.full_name, call.from_user.username)} принял(а) вызов в сборную {team['name']}!"
        cfg = CONFIGS[bot.id]
        if cfg.get("registry_autopost"):
            try:
                body, mode = prepare(bot.id, f"🌍 ЧМ | Вызов принят ! 🎉\n\n⚔️ {call.from_user.full_name}\n🏳️ Сборная: {nation_title(team)}")
                await bot.send_message(cfg["channel"], body, parse_mode=mode)
            except Exception:
                logging.exception("Не удалось опубликовать принятый вызов")
    else:
        inv["status"] = "declined"
        await safe_edit(call.message, f"❌ Вы отказались от вызова в сборную {team['name']}.")
        owner_text = f"❌ {person(call.from_user.full_name, call.from_user.username)} отказался(ась) от вызова в сборную {team['name']}."
    save_teams()
    try:
        await bot.send_message(inv["owner_id"], owner_text)
    except Exception:
        logging.warning("Не удалось уведомить владельца сборной")


@dp.message(Command("kick"), registry_on)
async def cmd_kick_reg(message: Message, command: CommandObject, bot: Bot):
    team = team_of_owner(bot.id, message.from_user.id)
    if not team:
        return await message.answer("⛔ Отчислять игроков может только владелец сборной.")
    target = await resolve_target(bot, message, command.args)
    if not target:
        return await message.answer("Использование: /kick @юзернейм (или ответом на сообщение игрока).")
    uid, name, _ = target
    if team["players"].pop(str(uid), None) is None:
        return await message.answer(f"{name} не в вашей сборной.")
    save_teams()
    await message.answer(f"🚪 {name} отчислен(а) из сборной {team['name']}.")
    try:
        await bot.send_message(uid, f"Вас отчислили из сборной {team['name']}.")
    except Exception:
        pass


@dp.message(Command("leavenation"), registry_on)
async def cmd_leave_reg(message: Message, bot: Bot):
    team = team_of_player(bot.id, message.from_user.id)
    if not team:
        return await message.answer("Вы не состоите в сборной.")
    team["players"].pop(str(message.from_user.id), None)
    save_teams()
    await message.answer(f"🚪 Вы покинули сборную {team['name']}.")
    try:
        await bot.send_message(team["owner_id"], f"🚪 {message.from_user.full_name} покинул(а) сборную {team['name']}.")
    except Exception:
        pass


USERS_FILE = "/data/bot_users.json" if os.path.isdir("/data") else "bot_users.json"
BOT_USERS = load_json(USERS_FILE)  # {id бота: [id пользователей, писавших боту в лс]}
BROADCASTS = {}  # ожидающие подтверждения рассылки


def remember_private_user(bot_id: int, uid: int) -> None:
    users = BOT_USERS.setdefault(str(bot_id), [])
    if uid not in users:
        users.append(uid)
        try:
            atomic_dump(USERS_FILE, BOT_USERS)
        except Exception:
            logging.exception("Не удалось сохранить список пользователей")


def forget_private_user(bot_id: int, uid: int) -> None:
    users = BOT_USERS.get(str(bot_id), [])
    if uid in users:
        users.remove(uid)


@dp.message(Command("broadcast"))
async def cmd_broadcast(message: Message, command: CommandObject, bot: Bot):
    """Рассылка всем, кто пользовался ботом: /broadcast текст (только владельцы, только в личке, с подтверждением)."""
    if message.chat.type != "private" or not panel_allowed(bot.id, message.from_user.id):
        raise SkipHandler
    text = (command.args or "").strip()
    if not text:
        return await message.answer("Использование: /broadcast текст рассылки\n\nБот покажет предпросмотр и спросит подтверждение.")
    users = BOT_USERS.get(str(bot.id), [])
    if not users:
        return await message.answer("Пока некому слать: список получателей пополняется, когда люди пишут боту в личку.")
    token = os.urandom(4).hex()
    BROADCASTS[token] = {"bot_id": bot.id, "text": text[:3800], "by": message.from_user.id}
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=f"✅ Отправить ({len(users)})", callback_data=f"bc:y:{token}"),
        InlineKeyboardButton(text="❌ Отмена", callback_data=f"bc:n:{token}"),
    ]])
    await message.answer(f"📣 Предпросмотр рассылки:\n\n{text[:3800]}\n\nПолучателей: {len(users)}", reply_markup=kb)


async def run_broadcast(bot: Bot, text: str, admin_id: int):
    sent = failed = 0
    for uid in list(BOT_USERS.get(str(bot.id), [])):
        try:
            await bot.send_message(uid, text)
            sent += 1
        except TelegramRetryAfter as e:
            await asyncio.sleep(e.retry_after)
            try:
                await bot.send_message(uid, text)
                sent += 1
            except Exception:
                failed += 1
        except Exception:
            failed += 1
            forget_private_user(bot.id, uid)  # заблокировал бота / аккаунт удалён
        await asyncio.sleep(0.05)  # не упираемся в лимиты Telegram
    try:
        atomic_dump(USERS_FILE, BOT_USERS)
    except Exception:
        logging.exception("Не удалось сохранить список пользователей")
    try:
        await bot.send_message(admin_id, f"📣 Рассылка завершена.\n✅ Доставлено: {sent}\n❌ Не доставлено: {failed}")
    except Exception:
        pass


@dp.callback_query(F.data.startswith("bc:"))
async def broadcast_confirm(call: CallbackQuery, bot: Bot):
    _, action, token = call.data.split(":", 2)
    item = BROADCASTS.get(token)
    if not item or item["bot_id"] != bot.id or call.from_user.id != item["by"]:
        await call.answer("Эта рассылка уже неактуальна.", show_alert=True)
        return
    BROADCASTS.pop(token, None)
    await call.answer()
    if action != "y":
        return await safe_edit(call.message, "❌ Рассылка отменена.")
    await safe_edit(call.message, "📣 Рассылка запущена, пришлю итог, когда закончу.")
    asyncio.create_task(run_broadcast(bot, item["text"], call.from_user.id))


async def is_owner(bot: Bot, cfg: dict, user_id: int) -> bool:
    owners = cfg.get("owners") or []
    if owners:
        return user_id in owners
    try:
        member = await bot.get_chat_member(cfg["admin_chat"], user_id)
        return member.status == "creator"
    except Exception:
        return False


ADMIN_FETCH_ERRORS = {}

async def get_admin_rows(bot: Bot, cfg: dict, *record_sets: dict) -> dict:
    """Возвращает известных участников текущей группы: Telegram-админов и тех, кто уже писал/получал варн."""
    members = {}
    ADMIN_FETCH_ERRORS.pop(str(bot.id), None)
    source_chat = cfg["admin_chat"]
    try:
        # Telegram Bot API не умеет выгружать полный список участников группы.
        # Этот вызов даёт стартовый список администраторов именно текущей группы.
        for a in await bot.get_chat_administrators(source_chat):
            if not a.user.is_bot:
                members[str(a.user.id)] = a.user.full_name
    except Exception as e:
        ADMIN_FETCH_ERRORS[str(bot.id)] = str(e)
        logging.exception("Не удалось получить админов текущей группы (chat_id=%s)", source_chat)

    # Добавляем всех участников, которых бот уже видел в сообщениях или записях о варнах.
    for records in record_sets:
        if not isinstance(records, dict):
            continue
        for uid, item in records.items():
            if isinstance(item, dict) and item.get("name"):
                members.setdefault(str(uid), item["name"])
    return members


async def admins_list_text(bot: Bot, cfg: dict, records: dict, with_error: bool = True) -> str:
    """Список известных участников группы и их варнов."""
    message_stats = ADMIN_MESSAGE_STATS.get(str(bot.id), {})
    names = await get_admin_rows(bot, cfg, records, message_stats)
    rows = []
    for uid, name in names.items():
        count = records.get(uid, {}).get("count", 0)
        rows.append((name, count))
    rows.sort(key=lambda r: (-r[1], r[0].lower()))
    if not rows:
        return ""
    result = "📋 Участники группы и варны:\n" + "\n".join(f"{name} — {count}/{warn_limit(bot.id)}" for name, count in rows)
    fetch_error = ADMIN_FETCH_ERRORS.get(str(bot.id))
    if fetch_error and with_error:
        result += "\n\n⚠️ Не удалось получить список администраторов группы: " + fetch_error[:250]
    return result


async def publish_event(message: Message, bot: Bot, cfg: dict, records: dict, event: str, note: str = ""):
    """Пишет событие (варн выдан/снят) в канал вместе со списком админов и отвечает в группе."""
    # В канал технические ошибки не попадают, они видны только в группе админов
    listing = await admins_list_text(bot, cfg, records, with_error=False)
    channel_text = event + ("\n\n" + listing if listing else "")
    try:
        text, mode = prepare(bot.id, channel_text)
        await bot.send_message(cfg["channel"], text, parse_mode=mode)
        status = f"📢 Опубликовано в {cfg['channel']}"
    except Exception as e:
        status = f"⚠️ В канал не опубликовано: {e}"
    await message.reply(event + (("\n\n" + note) if note else "") + "\n\n" + status)


@dp.message(is_group_command)
async def group_commands(message: Message, bot: Bot):
    cfg = CONFIGS[bot.id]
    if not cfg.get("commands"):
        return
    if message.chat.id != cfg["admin_chat"] and not (message.from_user and panel_allowed(bot.id, message.from_user.id)):
        return  # в чужих группах команды выполняются только для владельцев с доступом к панели
    action, rest = parse_command(message.text)
    records = WARNS.setdefault(str(bot.id), {})

    # Список варнов можно посмотреть любому участнику группы.
    if action == "warns":
        listing = await admins_list_text(bot, cfg, records)
        return await message.reply(listing or "Участников пока не удалось определить.")

    # Мут и размут: одному участнику или сразу всем («все»). Только админы группы и владелец бота.
    if action in ("mute", "unmute"):
        try:
            sender = await bot.get_chat_member(message.chat.id, message.from_user.id)
            admin_ok = sender.status in ("administrator", "creator")
        except Exception:
            admin_ok = False
        if not admin_ok and not await is_owner(bot, cfg, message.from_user.id):
            return await message.reply("⛔ Ограничивать и снимать мут могут только админы группы и владелец бота.")
        allow = ChatPermissions(can_send_messages=True, can_send_other_messages=True,
                                 can_send_polls=True, can_add_web_page_previews=True, can_invite_users=True)
        deny = ChatPermissions(can_send_messages=False)
        arg = rest.strip()
        if arg.lower() in ("все", "всем", "all", "everyone"):
            try:
                await bot.set_chat_permissions(message.chat.id, allow if action == "unmute" else deny)
            except Exception as e:
                return await message.reply(f"⚠️ Не удалось: {str(e)[:200]}\n"
                                            "Бот должен быть админом группы с правом «Ограничивать участников».")
            if action == "mute":
                return await message.reply("🔇 Мут для всех участников: писать в этой группе нельзя.\nСнять: /размут все")
            return await message.reply("🔊 Мут снят для всех: писать в группе снова можно.")
        target = await find_target_async(bot, message, arg)
        if not target:
            return await message.reply("Использование: /мут @юзернейм (или ответом на сообщение) · /мут все — для всех.\n"
                                        "Снять: /размут @юзернейм (ответом) · /размут все")
        uid, name, _ = target
        try:
            await bot.restrict_chat_member(message.chat.id, uid, permissions=deny if action == "mute" else allow)
        except Exception as e:
            return await message.reply(f"⚠️ Не удалось: {str(e)[:200]}\n"
                                        "Бот должен быть админом группы с правом «Ограничивать участников».")
        if action == "mute":
            return await message.reply(f"🔇 {name} получает мут: писать в этой группе нельзя.\nСнять: /размут (ответом на сообщение)")
        return await message.reply(f"🔊 {name} снова может писать в этой группе.")

    # Для ботов с отдельным списком warn_managers варнами управляют назначенные админы,
    # без проверки статуса владельца. Для остальных ботов сохраняется прежнее поведение.
    if action in ("warn", "unwarn") and "warn_managers" in cfg:
        if message.from_user.id not in cfg["warn_managers"]:
            return await message.reply("⛔ У вас нет права выдавать и снимать варны.")
    elif not await is_owner(bot, cfg, message.from_user.id):
        return await message.reply("⛔ Эта команда доступна только владельцу.")

    if action in ("regadmin", "unadmin"):
        managers = cfg.get("admin_managers")
        if managers and message.from_user.id not in managers:
            return await message.reply("⛔ Назначать и снимать админов может только владелец.")

    if action in ("ban", "unban"):
        if not feature_enabled(bot.id):
            return
        match = re.match(r"^(\d{5,})$", rest.strip())
        if not match:
            return await message.reply("Использование: /бан ID или /unban ID")
        uid = match.group(1)
        entries = BLACKLIST.setdefault(str(bot.id), [])
        if action == "ban":
            if uid not in entries:
                entries.append(uid)
                save_blacklist()
            return await message.reply(f"🚫 ID {uid} добавлен в чёрный список. Заявки этого пользователя не будут приниматься.")
        if uid in entries:
            entries.remove(uid)
            save_blacklist()
        return await message.reply(f"✅ ID {uid} удалён из чёрного списка.")

    target = await find_target_async(bot, message, rest)
    if not target:
        return await message.reply(
            "Ответьте командой на сообщение нужного человека, либо укажите @юзернейм или ID, например:\n"
            "/варн @username причина\n/варн 123456789 причина\n\n"
            "По @юзернейму бот находит только тех, кого уже видел (писал боту или в группу админов)."
        )
    uid, name, reason = target

    if action == "regadmin":
        try:
            await bot.promote_chat_member(cfg["channel"], uid, **ADMIN_RIGHTS)
            await message.reply(f"✅ {name} назначен(а) админом канала {cfg['channel']}.")
        except Exception as e:
            await message.reply(
                f"⚠️ Не удалось назначить админом: {e}\n"
                "Проверьте, что человек подписан на канал, а бот в канале админ с правом «Добавление администраторов»."
            )
        return

    if action == "unadmin":
        try:
            await bot.promote_chat_member(cfg["channel"], uid, **NO_RIGHTS)
        except Exception as e:
            return await message.reply(
                f"⚠️ Не удалось снять с админки: {e}\n"
                "Бот может снять только тех, кого сам назначил командой /регадмин. Остальных снимите вручную."
            )
        records.pop(str(uid), None)
        save_warns()
        return await publish_event(message, bot, cfg, records, f"🚫 {name} снят(а) с админки канала.")

    rec = records.setdefault(str(uid), {"name": name, "count": 0})
    rec["name"] = name

    if action == "unwarn":
        if rec["count"] <= 0:
            return await message.reply(f"У {name} нет варнов.")
        rec["count"] -= 1
        save_warns()
        event = f"✅ Варн снят: {name}\nВарнов: {rec['count']}/{warn_limit(bot.id)}"
        return await publish_event(message, bot, cfg, records, event)

    # action == "warn"
    rec["count"] += 1
    event = (
        f"⚠️ Варн выдан: {name}\n"
        f"Причина: {reason.strip() or 'не указана'}\n"
        f"Варнов: {rec['count']}/{warn_limit(bot.id)}"
    )
    note = ""
    if rec["count"] >= warn_limit(bot.id):
        try:
            await bot.promote_chat_member(cfg["channel"], uid, **NO_RIGHTS)
            event += f"\n\n🚫 {warn_limit(bot.id)} варнов: {name} снят(а) с админки канала."
            rec["count"] = 0
        except Exception as e:
            note = f"⚠️ Не удалось снять с админки автоматически: {e}\nСнимите вручную."
    save_warns()
    await publish_event(message, bot, cfg, records, event, note)


# ---------- Статистика сообщений участников группы (включается флагом message_stats) ----------
def load_admin_message_stats() -> dict:
    return load_json(ADMIN_STATS_FILE)


ADMIN_MESSAGE_STATS = load_admin_message_stats()


def save_admin_message_stats():
    try:
        atomic_dump(ADMIN_STATS_FILE, ADMIN_MESSAGE_STATS)
    except Exception:
        logging.exception("Не удалось сохранить статистику сообщений админов")


def asks_for_stats(text: str) -> bool:
    # Статистика вызывается, только если сообщение состоит из одного ключевого слова.
    # Знаки пунктуации после слова разрешены: «стата!» тоже сработает.
    normalized = (text or "").lower().replace("ё", "е").strip()
    return bool(re.fullmatch(r"(?:статистика|статистику|статистики|статистике|статой|стата|стату|статы|stats?)[.!?,…]*", normalized))


@dp.callback_query(F.data == "check_subs")
async def check_subs(call: CallbackQuery, bot: Bot):
    missing = await missing_subs(bot, call.from_user.id)
    if missing:
        return await call.answer("Вы подписались не на все каналы: " + ", ".join(str(c) for _, c, _ in missing), show_alert=True)
    await call.answer("Готово ✅")
    cfg = CONFIGS[bot.id]
    banner = cfg.get("start_banner") if feature_enabled(bot.id) else ""
    if banner:
        await call.message.answer_photo(banner, caption=start_text_of(bot.id), reply_markup=main_menu(bot.id))
    else:
        await safe_edit(call.message, start_text_of(bot.id), reply_markup=main_menu(bot.id))


@dp.callback_query(F.data == "back")
async def back(call: CallbackQuery, state: FSMContext, bot: Bot):
    await call.answer()
    await state.clear()
    cfg = CONFIGS[bot.id]
    banner = cfg.get("start_banner") if feature_enabled(bot.id) else ""
    if banner:
        await call.message.answer_photo(banner, caption=start_text_of(bot.id), reply_markup=main_menu(bot.id))
    else:
        await safe_edit(call.message, start_text_of(bot.id), reply_markup=main_menu(bot.id))


@dp.callback_query(F.data.in_(set(INFO_TITLES)))
async def show_info(call: CallbackQuery, bot: Bot):
    await call.answer()
    text = agents_text(bot.id) if call.data == "agents" else CONFIGS[bot.id].get("info", {}).get(call.data) or "Раздел пока не заполнен."
    await safe_edit(call.message, text, reply_markup=back_menu())


CLASSIC_FOOTBALL_BOT_ID = 7764049965


def classic_team_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1 основа", callback_data="classic_team:1"),
         InlineKeyboardButton(text="2 основа", callback_data="classic_team:2")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])


def classic_team_keyboard_for_club() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1 основа", callback_data="classic_club_team:1"),
         InlineKeyboardButton(text="2 основа", callback_data="classic_club_team:2")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])


def classic_club_mode_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="Свободный агент → клуб", callback_data="classic_club_mode:free")],
        [InlineKeyboardButton(text="Клуб → клуб", callback_data="classic_club_mode:club")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])


def classic_club_prompt(mode: str) -> str:
    if mode == "free":
        return "📝 Заполните заявку:\n\n<code>Ник:\nВ какой клуб:</code>"
    return "📝 Заполните заявку:\n\n<code>Ник:\nИз какого клуба:\nВ какой клуб:</code>"


@dp.callback_query(F.data.startswith("classic_club_team:"))
async def choose_classic_club_team(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != CLASSIC_FOOTBALL_BOT_ID:
        return
    team = call.data.split(":", 1)[1]
    if team not in ("1", "2"):
        return await call.answer("Выберите основу заново.", show_alert=True)
    await state.update_data(kind="club", club_team=f"{team} основа")
    await call.answer()
    await safe_edit(call.message, "🔁 Выберите тип перехода:", reply_markup=classic_club_mode_keyboard())


@dp.callback_query(F.data.startswith("classic_club_mode:"))
async def choose_classic_club_mode(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != CLASSIC_FOOTBALL_BOT_ID:
        return
    mode = call.data.split(":", 1)[1]
    if mode not in ("free", "club"):
        return await call.answer("Выберите тип перехода заново.", show_alert=True)
    data = await state.get_data()
    if data.get("kind") != "club" or not data.get("club_team"):
        return await call.answer("Начните заявку заново через меню.", show_alert=True)
    await state.update_data(club_mode=("Свободный агент → клуб" if mode == "free" else "Клуб → клуб"), club_mode_code=mode)
    await state.set_state(Form.text)
    await call.answer()
    await safe_edit(call.message, classic_club_prompt(mode), reply_markup=back_menu(), parse_mode="HTML")


POSITIONS = ["ГК", "ЦЗ", "ЛЗ", "ПЗ", "ЦП", "ЦАП", "ЦОП", "ЛВ", "ПВ", "НАП"]
def positions_for(bot_id: int) -> list:
    """Список позиций/ролей для бота (по умолчанию футбольные)."""
    return CONFIGS.get(bot_id, {}).get("positions") or POSITIONS


def pos_word(bot_id: int) -> str:
    return CONFIGS.get(bot_id, {}).get("pos_label", "позицию")


POS_KINDS = ("free", "return", "club", "end", "callup", "sell")  # заявки с одной позицией (поле pos)


def pos_buttons_for(bot_id: int, kind: str) -> bool:
    cfg = CONFIGS.get(bot_id, {})
    if not cfg.get("pos_buttons") or kind not in POS_KINDS:
        return False
    return any(key == "pos" for _, key in (get_req(bot_id, kind).get("fields") or []))


# Необязательные поля шаблона: ключ начинается с opt_, строка в посте появляется, только если поле заполнено
OPTIONAL_PREFIX = {"opt_srv": "🔗 Приватный сервер: ", "opt_lvl": "⭐ Уровень: ", "opt_time": "🕐 Время: ",
                   "opt_price": "💰 Цена: "}

PLATFORMS = ["Телефон", "ПК", "Консоль"]
PLAT_KINDS = ("free",)  # заявки с выбором платформы (поле plat)


def plat_buttons_for(bot_id: int, kind: str) -> bool:
    cfg = CONFIGS.get(bot_id, {})
    if not cfg.get("platform_buttons") or kind not in PLAT_KINDS:
        return False
    return any(key == "plat" for _, key in (get_req(bot_id, kind).get("fields") or []))


def active_fields(bot_id: int, kind: str, data: dict) -> list:
    """Поля шаблона: уже выбранные кнопками позиция и платформа из шаблона убираются."""
    fields = get_req(bot_id, kind)["fields"] or []
    skip = set()
    if data.get("pos") and pos_buttons_for(bot_id, kind):
        skip.add("pos")
    if data.get("plat") and plat_buttons_for(bot_id, kind):
        skip.add("plat")
    return [f for f in fields if f[1] not in skip]


def step_by_step(bot_id: int, kind: str) -> bool:
    """Заявка по шагам: бот спрашивает каждое поле отдельно (флаг step_by_step у бота)."""
    return bool(CONFIGS.get(bot_id, {}).get("step_by_step")) and bool(get_req(bot_id, kind).get("fields"))


async def ask_step(message: Message, state: FSMContext, fields: list, idx: int):
    await state.update_data(step_idx=idx)
    hint = "\nЧтобы пропустить, отправьте «-»" if fields[idx][1].startswith("opt_") else ""
    await message.answer(f"Шаг {idx + 1} из {len(fields)}\n✍️ {fields[idx][0]}:{hint}", reply_markup=back_menu())


async def start_step_form(message: Message, state: FSMContext, bot_id: int, kind: str, data: dict):
    await state.set_state(Form.text)
    await state.update_data(step_values={}, step_entities={})
    await ask_step(message, state, active_fields(bot_id, kind, data), 0)


def template_message(bot_id: int, kind: str, data: dict) -> str:
    head = ""
    if data.get("pos"):
        head += f"📍 {CONFIGS[bot_id].get('pos_title', 'Позиция')}: {data['pos']}\n"
    if data.get("plat"):
        head += f"🎮 Платформа: {data['plat']}\n"
    template = "\n".join(f"{label}:" for label, _ in active_fields(bot_id, kind, data))
    if CONFIGS[bot_id].get("name") == "Обычный TM":
        return f"<code>{template}</code>"
    return (
        (head + "\n" if head else "")
        + "Нажмите на шаблон, чтобы скопировать, заполните после двоеточий "
        "и отправьте одним сообщением (названия полей не меняйте):\n\n"
        f"<code>{template}</code>"
    )


def plat_keyboard() -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=p, callback_data=f"plat:{p}") for p in PLATFORMS]]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def pos_keyboard(selected=(), bot_id: int = None) -> InlineKeyboardMarkup:
    buttons = [
        InlineKeyboardButton(text=("✅ " + p) if p in selected else p, callback_data=f"pos:{p}")
        for p in (positions_for(bot_id) if bot_id else POSITIONS)
    ]
    rows = [buttons[i:i + 3] for i in range(0, len(buttons), 3)]
    rows.append([InlineKeyboardButton(text="➡️ Готово", callback_data="pos_done")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data.startswith("classic_team:"))
async def choose_classic_team(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != CLASSIC_FOOTBALL_BOT_ID:
        return
    team = call.data.split(":", 1)[1]
    if team not in ("1", "2"):
        return await call.answer("Выберите основу заново.", show_alert=True)
    await state.update_data(classic_team=f"{team} основа", kind="free", pos=None, pos_sel=[], classic_step="position")
    await call.answer()
    await safe_edit(call.message, "📍 Выберите позицию (можно несколько), затем нажмите «Готово»:", reply_markup=pos_keyboard())


@dp.callback_query(F.data.startswith("pos:"))
async def choose_pos(call: CallbackQuery, state: FSMContext, bot: Bot):
    """Нажатие на позицию включает или выключает её (можно выбрать несколько)."""
    code = call.data[4:]
    data = await state.get_data()
    kind = data.get("kind")
    plist = positions_for(bot.id)
    if code not in plist or not kind or not pos_buttons_for(bot.id, kind):
        return await call.answer("Начните заново через меню.", show_alert=True)
    selected = [p for p in plist if p in (data.get("pos_sel") or [])]
    if code in selected:
        selected.remove(code)
    else:
        selected.append(code)
    selected = [p for p in plist if p in selected]  # порядок как в списке
    await state.update_data(pos_sel=selected)
    await call.answer()
    try:
        await call.message.edit_reply_markup(reply_markup=pos_keyboard(selected, bot.id))
    except Exception:
        logging.debug("pos: клавиатура не изменилась", exc_info=True)


@dp.callback_query(F.data == "pos_done")
async def choose_pos_done(call: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    kind = data.get("kind")
    selected = [p for p in positions_for(bot.id) if p in (data.get("pos_sel") or [])]
    if not kind or not pos_buttons_for(bot.id, kind):
        return await call.answer("Начните заново через меню.", show_alert=True)
    if not selected:
        return await call.answer("Выберите хотя бы одну позицию.", show_alert=True)
    code = ", ".join(selected)
    await call.answer()
    await state.update_data(pos=code)
    data["pos"] = code
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "free" and data.get("classic_step") == "position":
        await state.update_data(classic_step="platform")
        return await safe_edit(call.message, "🎮 Выберите платформу:", reply_markup=plat_keyboard())
    if plat_buttons_for(bot.id, kind):
        return await safe_edit(call.message, "🎮 Выберите платформу:", reply_markup=plat_keyboard())
    if step_by_step(bot.id, kind):
        return await start_step_form(call.message, state, bot.id, kind, data)
    await state.set_state(Form.text)
    if CONFIGS[bot.id].get("name") == "Обычный TM":
        await safe_edit(call.message, "Заполните шаблон:", reply_markup=back_menu())
        await call.message.answer(template_message(bot.id, kind, data), parse_mode="HTML")
    else:
        await safe_edit(call.message, template_message(bot.id, kind, data), reply_markup=back_menu(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("plat:"))
async def choose_plat(call: CallbackQuery, state: FSMContext, bot: Bot):
    code = call.data[5:]
    data = await state.get_data()
    kind = data.get("kind")
    if code not in PLATFORMS or not kind or not plat_buttons_for(bot.id, kind):
        return await call.answer("Начните заново через меню.", show_alert=True)
    if pos_buttons_for(bot.id, kind) and not data.get("pos"):
        return await call.answer("Сначала выберите позицию. Начните заново через меню.", show_alert=True)
    await call.answer()
    await state.update_data(plat=code)
    data["plat"] = code
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "free" and data.get("classic_step") == "platform":
        await state.update_data(classic_step="nick")
        await state.set_state(Form.text)
        return await safe_edit(call.message, "✍️ Введите свой игровой ник:", reply_markup=back_menu())
    if step_by_step(bot.id, kind):
        return await start_step_form(call.message, state, bot.id, kind, data)
    await state.set_state(Form.text)
    if CONFIGS[bot.id].get("name") == "Обычный TM":
        await safe_edit(call.message, "Заполните шаблон:", reply_markup=back_menu())
        await call.message.answer(template_message(bot.id, kind, data), parse_mode="HTML")
    else:
        await safe_edit(call.message, template_message(bot.id, kind, data), reply_markup=back_menu(), parse_mode="HTML")


@dp.callback_query(F.data.in_(set(REQUESTS)))
async def ask_text(call: CallbackQuery, state: FSMContext, bot: Bot):
    if feature_enabled(bot.id) and is_blacklisted(bot.id, call.from_user.id):
        return await call.answer("⛔ Вам запрещено подавать заявки.", show_alert=True)
    missing = await missing_subs(bot, call.from_user.id)
    if missing:
        await call.answer()
        text, kb = subs_message(missing)
        return await safe_edit(call.message, text, reply_markup=kb)
    if not is_open(bot_id=bot.id):
        return await call.answer(CLOSED_TEXT, show_alert=True)
    left = cooldown_left(bot.id, call.from_user.id)
    if left:
        return await call.answer(f"⏳ Подождите {left} сек. перед следующей заявкой", show_alert=True)
    await call.answer()
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and call.data == "free":
        await state.set_state(None)
        await state.update_data(kind="free", classic_team=None, classic_step="team", pos=None, pos_sel=[], plat=None)
        return await safe_edit(call.message, "🏆 Выберите основу:", reply_markup=classic_team_keyboard())
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and call.data == "club":
        await state.set_state(None)
        await state.update_data(kind="club", club_team=None, club_mode=None)
        return await safe_edit(call.message, "🏆 Выберите основу:", reply_markup=classic_team_keyboard_for_club())
    if pos_buttons_for(bot.id, call.data):
        await state.set_state(None)
        await state.update_data(kind=call.data, pos=None, pos_sel=[], plat=None)
        return await safe_edit(call.message, f"📍 Выберите {pos_word(bot.id)} (можно несколько), затем нажмите «Готово»:", reply_markup=pos_keyboard((), bot.id))
    await state.set_state(Form.text)
    await state.update_data(kind=call.data, pos=None, pos_sel=[], plat=None)
    if step_by_step(bot.id, call.data):
        return await start_step_form(call.message, state, bot.id, call.data, await state.get_data())
    req = get_req(bot.id, call.data)
    if req["fields"]:
        template = "\n".join(f"{label}:" for label, _ in req["fields"])
        if CONFIGS[bot.id].get("name") == "Обычный TM":
            await safe_edit(call.message, "Заполните шаблон:", reply_markup=back_menu())
            await call.message.answer(f"<code>{template}</code>", parse_mode="HTML")
        else:
            text = (
                "Нажмите на шаблон, чтобы скопировать, заполните после двоеточий "
                "и отправьте одним сообщением (названия полей не меняйте):\n\n"
                f"<code>{template}</code>"
            )
            await safe_edit(call.message, text, reply_markup=back_menu(), parse_mode="HTML")
    else:
        await safe_edit(call.message, req["hint"], reply_markup=back_menu(), parse_mode="HTML")
    if req.get("sticker"):
        try:
            await bot.send_sticker(call.message.chat.id, req["sticker"])
        except Exception:
            logging.exception("Не удалось отправить стикер")


URGENT_PREFIX = "🔥 СРОЧНО\n"


def preview_keyboard(bot_id: int = None, urgent: bool = False) -> InlineKeyboardMarkup:
    rows = [[
        InlineKeyboardButton(text="📨 Отправить", callback_data="preview_send"),
        InlineKeyboardButton(text="✏️ Исправить", callback_data="preview_edit"),
    ]]
    if bot_id is not None and CONFIGS.get(bot_id, {}).get("urgent_button"):
        rows.append([InlineKeyboardButton(
            text="🔥 Срочно: ✅ включено" if urgent else "🔥 Срочно: выключено",
            callback_data="preview_urgent",
        )])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def preview_text(body: str) -> str:
    return "👀 Предпросмотр заявки\n\n" + body + "\n\nПроверьте текст перед отправкой."


@dp.callback_query(F.data == "preview_urgent", Form.preview)
async def preview_urgent(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not CONFIGS[bot.id].get("urgent_button"):
        return await call.answer()
    data = await state.get_data()
    body = data.get("body")
    mode = "HTML" if data.get("body_html") else None
    if not body:
        await state.clear()
        return await call.answer("Заявка устарела. Начните заново.", show_alert=True)
    urgent = not data.get("urgent")
    base = body[len(URGENT_PREFIX):] if body.startswith(URGENT_PREFIX) else body
    new_body = URGENT_PREFIX + base if urgent else base
    text = preview_text(new_body)
    kb = preview_keyboard(bot.id, urgent)
    try:
        if call.message.photo or call.message.video:
            await call.message.edit_caption(caption=text, reply_markup=kb, parse_mode=mode)
        else:
            await safe_edit(call.message, text, reply_markup=kb, parse_mode=mode)
    except Exception:
        logging.exception("Не удалось обновить предпросмотр")
        return await call.answer("Не удалось включить: текст слишком длинный.", show_alert=True)
    await state.update_data(body=new_body, urgent=urgent)
    await call.answer()


async def show_request_preview(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    if not data.get("body") or not data.get("kind"):
        await state.clear()
        return await message.answer("Заявка устарела. Начните заново через меню.", reply_markup=main_menu(bot.id))
    await state.set_state(Form.preview)
    mode = "HTML" if data.get("body_html") else None
    preview = preview_text(data["body"])
    media_type, media_id = data.get("draft_media_type"), data.get("draft_media_id")
    if media_type in ("photo", "video") and len(preview) <= 1024:
        send_media = bot.send_photo if media_type == "photo" else bot.send_video
        await send_media(message.chat.id, media_id, caption=preview, reply_markup=preview_keyboard(bot.id, bool(data.get('urgent'))), parse_mode=mode)
    elif media_type in ("photo", "video"):
        send_media = bot.send_photo if media_type == "photo" else bot.send_video
        await send_media(message.chat.id, media_id)
        await message.answer(preview, reply_markup=preview_keyboard(bot.id, bool(data.get('urgent'))), parse_mode=mode)
    else:
        await message.answer(preview, reply_markup=preview_keyboard(bot.id, bool(data.get('urgent'))), parse_mode=mode)


@dp.callback_query(F.data == "preview_send", Form.preview)
async def preview_send(call: CallbackQuery, state: FSMContext, bot: Bot):
    if feature_enabled(bot.id) and is_blacklisted(bot.id, call.from_user.id):
        await state.clear()
        return await call.answer("⛔ Вам запрещено подавать заявки.", show_alert=True)
    if not is_open(bot_id=bot.id):
        await state.clear()
        return await call.answer(CLOSED_TEXT, show_alert=True)
    ukey = (bot.id, call.from_user.id)
    if ukey in SUBMITTING:
        return await call.answer("Заявка уже отправляется.", show_alert=True)
    data = await state.get_data()
    if not data.get("body") or not data.get("kind"):
        await state.clear()
        return await call.answer("Заявка устарела. Начните заново.", show_alert=True)
    SUBMITTING.add(ukey)
    try:
        await submit_saved_request(bot, data, data.get("draft_media_type"), data.get("draft_media_id"))
        LAST_SUBMIT[(bot.id, call.from_user.id)] = time.monotonic()
        await state.clear()
        await call.answer("Заявка отправлена")
        try:
            await call.message.edit_caption(caption="✅ Заявка отправлена, ожидайте ответа.", reply_markup=back_menu())
        except Exception:
            try:
                await safe_edit(call.message, "✅ Заявка отправлена, ожидайте ответа.", reply_markup=back_menu())
            except Exception:
                await bot.send_message(call.from_user.id, "✅ Заявка отправлена, ожидайте ответа.", reply_markup=back_menu())
    except Exception:
        logging.exception("Не удалось отправить подтверждённую заявку")
        await call.answer("Не удалось отправить заявку. Попробуйте ещё раз.", show_alert=True)
    finally:
        SUBMITTING.discard(ukey)


@dp.callback_query(F.data == "preview_edit", Form.preview)
async def preview_edit(call: CallbackQuery, state: FSMContext, bot: Bot):
    data = await state.get_data()
    kind = data.get("kind")
    await state.update_data(draft_media_type=None, draft_media_id=None)
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "free":
        # анкета свободного агента проходится заново с выбора основы
        await state.set_state(None)
        await state.update_data(classic_team=None, classic_step="team", pos=None, pos_sel=[], plat=None)
        await call.message.answer("🏆 Выберите основу:", reply_markup=classic_team_keyboard())
        return await call.answer()
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "club" and data.get("club_mode_code"):
        await state.set_state(Form.text)
        await call.message.answer(classic_club_prompt(data["club_mode_code"]), parse_mode="HTML", reply_markup=back_menu())
        return await call.answer()
    if step_by_step(bot.id, kind):
        await start_step_form(call.message, state, bot.id, kind, data)
        return await call.answer()
    await state.set_state(Form.text)
    req = get_req(bot.id, kind)
    if req["fields"]:
        template = "\n".join(f"{label}:" for label, _ in active_fields(bot.id, kind, data))
        text = "Исправьте шаблон и отправьте заново:\n\n" + f"<code>{template}</code>"
        await call.message.answer(text, parse_mode="HTML", reply_markup=back_menu())
    else:
        await call.message.answer("Отправьте исправленный текст заявки одним сообщением:", reply_markup=back_menu())
    await call.answer()


# ===================== HLTV ACL: правка заявки перед публикацией =====================
# Включается флагом "hltv": True у бота. К кнопкам «Принять / Отклонить» добавляются
# «Изменить текст», «Заменить фото» и «Удалить заявку» — прямо в личке админа.
class HltvApp(StatesGroup):
    body = State()
    photo = State()


def card_kb(bot_id: int, user_id: int, kind: str) -> InlineKeyboardMarkup:
    """Кнопки под заявкой в админ-чате."""
    if not CONFIGS.get(bot_id, {}).get("hltv"):
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ Принять", callback_data=f"acc:{user_id}:{kind}"),
            InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rej:{user_id}:{kind}"),
        ]])
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Опубликовать в канал", callback_data=f"acc:{user_id}:{kind}")],
        [InlineKeyboardButton(text="✏️ Изменить текст", callback_data="hltv:edit"),
         InlineKeyboardButton(text="🖼 Заменить фото", callback_data="hltv:photo")],
        [InlineKeyboardButton(text="❌ Отклонить", callback_data=f"rej:{user_id}:{kind}"),
         InlineKeyboardButton(text="🗑 Удалить", callback_data="hltv:del")],
    ])


def hltv_card_ok(call: CallbackQuery, bot: Bot) -> bool:
    cfg = CONFIGS.get(bot.id, {})
    return bool(cfg.get("hltv")) and call.message is not None and call.message.chat.id == cfg.get("admin_chat")


@dp.callback_query(F.data.in_({"hltv:edit", "hltv:photo", "hltv:del"}))
async def hltv_card_action(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not hltv_card_ok(call, bot):
        return await call.answer()
    key = (bot.id, call.message.chat.id, call.message.message_id)
    if key in PROCESSED:
        return await call.answer("Эту заявку уже обработали", show_alert=True)
    text = call.message.text or call.message.caption or ""
    if call.data == "hltv:del":
        PROCESSED.add(key)
        PENDING_MEDIA.pop(key, None)
        try:
            await call.message.delete()
        except Exception:
            logging.exception("HLTV: не удалось удалить заявку из админ-чата")
        return await call.answer("Заявка удалена")
    if call.data == "hltv:photo":
        await state.set_state(HltvApp.photo)
        await state.update_data(h_chat=call.message.chat.id, h_msg=call.message.message_id, h_text=text)
        await call.answer()
        return await call.message.answer("🖼 Пришлите новое фото к этой заявке одним сообщением.")
    await state.set_state(HltvApp.body)
    await state.update_data(h_chat=call.message.chat.id, h_msg=call.message.message_id,
                            h_head=text.split("\n\n", 1)[0], h_photo=bool(call.message.photo))
    await call.answer()
    await call.message.answer(
        "✏️ Отправьте новый текст публикации одним сообщением.\n"
        "Шапку «📩 … Заявка: … От: …» бот оставит как есть — заменится только сам пост."
    )


@dp.message(HltvApp.body, F.text)
async def hltv_edit_apply(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    if message.chat.id != data.get("h_chat") or (message.text or "").startswith("/"):
        raise SkipHandler
    if (bot.id, data.get("h_chat"), data.get("h_msg")) in PROCESSED:
        await state.clear()
        return await message.answer("Эта заявка уже обработана — правка больше не нужна.")
    body = message.text.strip()
    if not body or len(body) > 3500:
        return await message.answer("Текст от 1 до 3500 символов. Попробуйте ещё раз.")
    new_text = f"{data.get('h_head', '')}\n\n{body}"
    try:
        if data.get("h_photo"):
            await bot.edit_message_caption(chat_id=data["h_chat"], message_id=data["h_msg"],
                                           caption=new_text[:CAPTION_LIMIT])
        else:
            await bot.edit_message_text(chat_id=data["h_chat"], message_id=data["h_msg"], text=new_text)
    except Exception as e:
        return await message.answer(f"⚠️ Не смог заменить текст: {str(e)[:250]}")
    await state.clear()
    await message.answer("✅ Текст обновлён. Кнопка «📢 Опубликовать в канал» отправит уже исправленный вариант.")


@dp.message(HltvApp.photo, F.photo)
async def hltv_photo_apply(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    if message.chat.id != data.get("h_chat"):
        raise SkipHandler
    if (bot.id, data.get("h_chat"), data.get("h_msg")) in PROCESSED:
        await state.clear()
        return await message.answer("Эта заявка уже обработана — фото менять не нужно.")
    photo_id = message.photo[-1].file_id
    PENDING_MEDIA[(bot.id, data["h_chat"], data["h_msg"])] = ("photo", photo_id)
    caption = (data.get("h_text") or "").strip()
    try:
        await bot.edit_message_media(chat_id=data["h_chat"], message_id=data["h_msg"],
                                     media=InputMediaPhoto(media=photo_id,
                                                           caption=caption[:CAPTION_LIMIT] if caption else None))
        note = "✅ Фото заменено — оно уже в карточке заявки."
    except Exception:
        # сообщение было без фото: картинку не показать, но в публикацию она попадёт
        note = "✅ Фото сохранено: уйдёт в публикацию вместе с текстом."
    await state.clear()
    await message.answer(note)


@dp.message(HltvApp.photo)
async def hltv_photo_other(message: Message, state: FSMContext):
    data = await state.get_data()
    if message.chat.id != data.get("h_chat"):
        raise SkipHandler
    await message.answer("Пришлите фото одним сообщением (или опубликуйте/отклоните заявку кнопкой выше).")
# =====================================================================================


# ===================== HLTV ACL: профили игроков (система HLTV в боте) =====================
# Флаг "hltv": True. Кнопки меню: hltv_me (мой профиль / регистрация), hltv_find (поиск), hltv_top (топ).
# Игрок регистрируется сам (ник, команда, амплуа). Статистику, достижения и карьеру ведут админы командами:
#   /hstat ник матчи убийства смерти [рейтинг]   /hach ник текст   /hachdel ник №
#   /hcareer ник Команда | период   /hcareerdel ник №   /hdel ник   /hlist   /hhelp
HLTV_PLAYERS_FILE = "/data/hltv_players.json" if os.path.isdir("/data") else "hltv_players.json"
HLTV_PLAYERS = load_json(HLTV_PLAYERS_FILE)


def hltv_save():
    atomic_dump(HLTV_PLAYERS_FILE, HLTV_PLAYERS)


class HltvReg(StatesGroup):
    nick = State()
    team = State()
    role = State()
    edit = State()
    find = State()


def _h(s) -> str:
    import html as _html
    return _html.escape(str(s))


def hltv_find_by_nick(nick: str):
    n = nick.strip().lstrip("@").lower()
    for uid, p in HLTV_PLAYERS.items():
        if p.get("nick", "").lower() == n:
            return uid, p
    return None, None


def hltv_kd(p: dict) -> str:
    st = p.get("stats") or {}
    k, d = st.get("kills"), st.get("deaths")
    if k is None or d is None:
        return "—"
    return f"{k / d:.2f}" if d else f"{float(k):.2f}"


def hltv_profile_text(p: dict) -> str:
    st = p.get("stats") or {}

    def v(x):
        return "—" if x is None else _h(x)

    lines = [
        "📊 <b>HLTV ACL · PLAYER PROFILE</b>", "",
        f"🎮 <b>Ник:</b> {_h(p.get('nick', '—'))}",
        f"🛡 <b>Команда:</b> {_h(p.get('team') or 'Свободный агент')}",
        f"🎯 <b>Амплуа:</b> {_h(p.get('role') or '—')}",
    ]
    if p.get("bio"):
        lines.append(f"💬 <b>О себе:</b> {_h(p['bio'])}")
    lines += ["", "📈 <b>Статистика</b>",
              f"• Матчи: {v(st.get('matches'))}",
              f"• Убийства: {v(st.get('kills'))}",
              f"• Смерти: {v(st.get('deaths'))}",
              f"• K/D: {hltv_kd(p)}",
              f"• Рейтинг: {v(st.get('rating'))}", ""]
    ach = p.get("achievements") or []
    lines.append("🏆 <b>Достижения</b>")
    lines += [f"{i}. {_h(a)}" for i, a in enumerate(ach, 1)] or ["Пока нет"]
    lines.append("")
    car = p.get("career") or []
    lines.append("📜 <b>Карьера</b>")
    lines += [f"{i}. {_h(c)}" for i, c in enumerate(car, 1)] or ["Пока нет"]
    lines += ["", "🏆 HLTV ACL — статистика, карьера и история игроков в одном месте!"]
    return "\n".join(lines)


def hltv_on(bot_id: int) -> bool:
    return bool(CONFIGS.get(bot_id, {}).get("hltv"))


def hltv_home_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data="back")]])


def hltv_own_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✏️ Ник", callback_data="hltv_ed:nick"),
         InlineKeyboardButton(text="✏️ Команда", callback_data="hltv_ed:team")],
        [InlineKeyboardButton(text="✏️ Амплуа", callback_data="hltv_ed:role"),
         InlineKeyboardButton(text="✏️ О себе", callback_data="hltv_ed:bio")],
        [InlineKeyboardButton(text="🗑 Удалить профиль", callback_data="hltv_del")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="back")],
    ])


@dp.callback_query(F.data == "hltv_me")
async def hltv_me(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id):
        return await call.answer()
    await call.answer()
    await state.clear()
    p = HLTV_PLAYERS.get(str(call.from_user.id))
    if p:
        return await safe_edit(call.message, hltv_profile_text(p), reply_markup=hltv_own_kb(), parse_mode="HTML")
    await state.set_state(HltvReg.nick)
    await safe_edit(call.message,
                    "📝 <b>Регистрация в HLTV ACL</b>\n\nПройдите регистрацию — и ваш профиль появится в боте.\n\n"
                    "🎮 Напишите свой игровой ник (Roblox):", reply_markup=hltv_home_kb(), parse_mode="HTML")


def _cmd_guard(message: Message, state_name=None):
    return bool(message.text) and message.text.startswith("/")


@dp.message(HltvReg.nick, F.text)
async def hltv_reg_nick(message: Message, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or _cmd_guard(message):
        raise SkipHandler
    nick = message.text.strip().lstrip("@")
    if not (2 <= len(nick) <= 24) or "\n" in nick or " " in nick:
        return await message.answer("Ник: 2–24 символа, без пробелов. Напишите ещё раз:")
    uid, _ = hltv_find_by_nick(nick)
    if uid and uid != str(message.from_user.id):
        return await message.answer("Этот ник уже занят другим игроком. Напишите другой:")
    await state.update_data(nick=nick)
    await state.set_state(HltvReg.team)
    await message.answer("🛡 Название вашей команды (или «-», если свободный агент):")


@dp.message(HltvReg.team, F.text)
async def hltv_reg_team(message: Message, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or _cmd_guard(message):
        raise SkipHandler
    team = message.text.strip()[:40]
    await state.update_data(team="" if team in ("-", "—") else team)
    await state.set_state(HltvReg.role)
    await message.answer("🎯 Ваше амплуа (например: Entry, AWP, Support, Lurker, IGL):")


@dp.message(HltvReg.role, F.text)
async def hltv_reg_role(message: Message, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or _cmd_guard(message):
        raise SkipHandler
    data = await state.get_data()
    await state.clear()
    HLTV_PLAYERS[str(message.from_user.id)] = {
        "nick": data["nick"], "team": data.get("team", ""), "role": message.text.strip()[:30],
        "bio": "", "stats": {}, "achievements": [], "career": [],
        "username": message.from_user.username or "", "created": int(time.time()),
    }
    hltv_save()
    await message.answer("✅ Вы зарегистрированы! Статистику, достижения и карьеру вносят администраторы.")
    await message.answer(hltv_profile_text(HLTV_PLAYERS[str(message.from_user.id)]),
                         reply_markup=hltv_own_kb(), parse_mode="HTML")


@dp.callback_query(F.data.startswith("hltv_ed:"))
async def hltv_edit_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or str(call.from_user.id) not in HLTV_PLAYERS:
        return await call.answer()
    field = call.data.split(":", 1)[1]
    names = {"nick": "новый ник", "team": "новую команду (или «-»)", "role": "новое амплуа", "bio": "текст «О себе» (до 150 символов)"}
    if field not in names:
        return await call.answer()
    await call.answer()
    await state.set_state(HltvReg.edit)
    await state.update_data(field=field)
    await call.message.answer(f"Напишите {names[field]}:")


@dp.message(HltvReg.edit, F.text)
async def hltv_edit_apply2(message: Message, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or _cmd_guard(message):
        raise SkipHandler
    uid = str(message.from_user.id)
    p = HLTV_PLAYERS.get(uid)
    data = await state.get_data()
    field = data.get("field")
    if not p or field not in ("nick", "team", "role", "bio"):
        await state.clear()
        return
    val = message.text.strip()
    if field == "nick":
        val = val.lstrip("@")
        if not (2 <= len(val) <= 24) or " " in val:
            return await message.answer("Ник: 2–24 символа, без пробелов. Ещё раз:")
        other, _ = hltv_find_by_nick(val)
        if other and other != uid:
            return await message.answer("Ник занят. Напишите другой:")
    if field == "team" and val in ("-", "—"):
        val = ""
    p[field] = val[:150 if field == "bio" else 40]
    hltv_save()
    await state.clear()
    await message.answer(hltv_profile_text(p), reply_markup=hltv_own_kb(), parse_mode="HTML")


@dp.callback_query(F.data == "hltv_del")
async def hltv_del(call: CallbackQuery, bot: Bot):
    if not hltv_on(bot.id):
        return await call.answer()
    await call.answer()
    await call.message.answer("Удалить профиль вместе со статистикой?", reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🗑 Да, удалить", callback_data="hltv_del_y"),
        InlineKeyboardButton(text="Отмена", callback_data="back")]]))


@dp.callback_query(F.data == "hltv_del_y")
async def hltv_del_yes(call: CallbackQuery, bot: Bot):
    if hltv_on(bot.id) and HLTV_PLAYERS.pop(str(call.from_user.id), None) is not None:
        hltv_save()
    await call.answer("Профиль удалён")
    await call.message.answer("Профиль удалён. Можно зарегистрироваться заново в меню.", reply_markup=hltv_home_kb())


def hltv_list_kb(items) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"{p['nick']} · {p.get('team') or 'FA'}", callback_data=f"hltv_p:{uid}")]
            for uid, p in items]
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.callback_query(F.data == "hltv_find")
async def hltv_find_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id):
        return await call.answer()
    await call.answer()
    await state.set_state(HltvReg.find)
    await safe_edit(call.message, "🔎 Напишите ник игрока (можно часть ника):", reply_markup=hltv_home_kb())


@dp.message(HltvReg.find, F.text)
async def hltv_find_apply(message: Message, state: FSMContext, bot: Bot):
    if not hltv_on(bot.id) or _cmd_guard(message):
        raise SkipHandler
    q = message.text.strip().lstrip("@").lower()
    uid, p = hltv_find_by_nick(q)
    if p:
        await state.clear()
        return await message.answer(hltv_profile_text(p), reply_markup=hltv_home_kb(), parse_mode="HTML")
    found = [(u, x) for u, x in HLTV_PLAYERS.items() if q in x.get("nick", "").lower()][:8]
    if not found:
        return await message.answer("Никого не нашёл. Попробуйте другой ник или /start для выхода:")
    await state.clear()
    await message.answer("Найдено:", reply_markup=hltv_list_kb(found))


@dp.callback_query(F.data.startswith("hltv_p:"))
async def hltv_open_profile(call: CallbackQuery, bot: Bot):
    if not hltv_on(bot.id):
        return await call.answer()
    p = HLTV_PLAYERS.get(call.data.split(":", 1)[1])
    if not p:
        return await call.answer("Профиль не найден", show_alert=True)
    await call.answer()
    await call.message.answer(hltv_profile_text(p), reply_markup=hltv_home_kb(), parse_mode="HTML")


@dp.callback_query(F.data == "hltv_top")
async def hltv_top(call: CallbackQuery, bot: Bot):
    if not hltv_on(bot.id):
        return await call.answer()
    await call.answer()

    def key(item):
        st = item[1].get("stats") or {}
        kd = float(hltv_kd(item[1])) if hltv_kd(item[1]) != "—" else -1
        return (st.get("rating") if st.get("rating") is not None else -1, kd, st.get("kills") or 0)

    items = sorted(HLTV_PLAYERS.items(), key=key, reverse=True)[:10]
    if not items:
        return await safe_edit(call.message, "Пока нет зарегистрированных игроков.", reply_markup=hltv_home_kb())
    lines = ["🏆 <b>Топ игроков HLTV ACL</b>\n"]
    for i, (uid, p) in enumerate(items, 1):
        st = p.get("stats") or {}
        r = st.get("rating")
        lines.append(f"{i}. <b>{_h(p['nick'])}</b> — рейтинг {r if r is not None else '—'} · K/D {hltv_kd(p)}")
    await safe_edit(call.message, "\n".join(lines), reply_markup=hltv_list_kb(items), parse_mode="HTML")


# ---- команды админов (в личке с ботом / в админ-чате) ----
def _h_admin(message: Message, bot: Bot) -> bool:
    return hltv_on(bot.id) and bool(message.from_user) and panel_allowed(bot.id, message.from_user.id)


@dp.message(Command("hhelp"))
async def hltv_help(message: Message, bot: Bot):
    if not _h_admin(message, bot):
        return
    await message.answer(
        "🛠 HLTV: команды админа\n\n"
        "/hstat ник матчи убийства смерти [рейтинг] — статистика\n"
        "/hach ник текст — добавить достижение\n/hachdel ник № — удалить достижение\n"
        "/hcareer ник Команда | период — добавить в карьеру\n/hcareerdel ник № — удалить запись\n"
        "/hdel ник — удалить профиль\n/hlist — все игроки")


async def _h_target(message: Message, command: CommandObject, bot: Bot, need: int):
    parts = (command.args or "").split()
    if len(parts) < need:
        await message.answer("Не хватает данных, смотри /hhelp")
        return None, None, parts
    uid, p = hltv_find_by_nick(parts[0])
    if not p:
        await message.answer(f"Игрок «{parts[0]}» не найден (/hlist)")
        return None, None, parts
    return uid, p, parts


@dp.message(Command("hstat"))
async def hltv_stat(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 4)
    if not p:
        return
    try:
        matches, kills, deaths = int(parts[1]), int(parts[2]), int(parts[3])
        rating = float(parts[4].replace(",", ".")) if len(parts) > 4 else (p.get("stats") or {}).get("rating")
    except ValueError:
        return await message.answer("Формат: /hstat ник матчи убийства смерти [рейтинг], числа")
    p["stats"] = {"matches": matches, "kills": kills, "deaths": deaths, "rating": rating}
    hltv_save()
    await message.answer(f"✅ Статистика {p['nick']} обновлена. K/D: {hltv_kd(p)}")
    try:
        await bot.send_message(int(uid), "📊 Ваша статистика в HLTV ACL обновлена! Загляните в «Мой профиль».")
    except Exception:
        pass


@dp.message(Command("hach"))
async def hltv_ach(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 2)
    if not p:
        return
    text = (command.args or "").split(None, 1)[1].strip()[:120]
    p.setdefault("achievements", []).append(text)
    hltv_save()
    await message.answer(f"🏆 Достижение добавлено игроку {p['nick']}.")
    try:
        await bot.send_message(int(uid), f"🏆 Вам добавлено достижение: {text}")
    except Exception:
        pass


@dp.message(Command("hachdel"))
async def hltv_ach_del(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 2)
    if not p:
        return
    try:
        p["achievements"].pop(int(parts[1]) - 1)
    except Exception:
        return await message.answer("Нет такого номера.")
    hltv_save()
    await message.answer("Удалено.")


@dp.message(Command("hcareer"))
async def hltv_career(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 2)
    if not p:
        return
    text = (command.args or "").split(None, 1)[1].strip()[:120]
    p.setdefault("career", []).append(text)
    hltv_save()
    await message.answer(f"📜 Запись добавлена в карьеру {p['nick']}.")


@dp.message(Command("hcareerdel"))
async def hltv_career_del(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 2)
    if not p:
        return
    try:
        p["career"].pop(int(parts[1]) - 1)
    except Exception:
        return await message.answer("Нет такого номера.")
    hltv_save()
    await message.answer("Удалено.")


@dp.message(Command("hdel"))
async def hltv_del_cmd(message: Message, command: CommandObject, bot: Bot):
    if not _h_admin(message, bot):
        return
    uid, p, parts = await _h_target(message, command, bot, 1)
    if not p:
        return
    HLTV_PLAYERS.pop(uid, None)
    hltv_save()
    await message.answer(f"🗑 Профиль {p['nick']} удалён.")


@dp.message(Command("hlist"))
async def hltv_list_cmd(message: Message, bot: Bot):
    if not _h_admin(message, bot):
        return
    rows = [f"• {p['nick']} · {p.get('team') or 'FA'} · {p.get('role') or '—'}" for p in HLTV_PLAYERS.values()]
    await message.answer(f"Игроков: {len(rows)}\n" + "\n".join(rows[:80]) if rows else "Пока никого.")
# =====================================================================================


# ===================== Простые команды управления (без правки кода) =====================
# Только владельцы бота (owners). Работают в личке с ботом и в группе админов.
#   /addadmin  — назначить админа бота (получает /admin панель и варны)   /deladmin — снять
#   /addowner  — назначить владельца   /delowner — снять владельца
#   /admins    — список    /info — настройки бота    /setchannel @канал    /setchat — эта группа = группа админов
# Кого назначать: ответом на сообщение человека, или @юзернейм, или числовой ID.
ROLES_FILE = "/data/bot_roles.json" if os.path.isdir("/data") else "bot_roles.json"
ROLES = load_json(ROLES_FILE)


def roles_of(bot_id: int) -> dict:
    r = ROLES.setdefault(str(bot_id), {})
    for k in ("add_admin", "add_owner", "removed"):
        r.setdefault(k, [])
    return r


def roles_apply():
    """Накладывает сохранённые команды на конфиги: конфиг + добавленные − снятые (главный владелец неприкосновенен)."""
    for bid_s, r in ROLES.items():
        cfg = CONFIGS.get(int(bid_s))
        if not cfg:
            continue
        removed = set(r.get("removed", []))
        for key, src in (("admin_managers", "add_admin"), ("warn_managers", "add_admin"), ("owners", "add_owner")):
            lst = cfg.setdefault(key, [])
            for uid in r.get(src, []):
                if uid not in lst:
                    lst.append(uid)
            lst[:] = [u for u in lst if u == SUPER_ADMIN or u not in removed]
        for uid in r.get("add_owner", []):          # владелец — это ещё и админ
            for key in ("admin_managers", "warn_managers"):
                if uid not in cfg[key]:
                    cfg[key].append(uid)
        if r.get("channel"):
            cfg["channel"] = r["channel"]
        if r.get("admin_chat"):
            cfg["admin_chat"] = r["admin_chat"]


roles_apply()


def _is_bot_owner(bot_id: int, uid: int) -> bool:
    return uid in CONFIGS.get(bot_id, {}).get("owners", [])


async def _roles_target(message: Message, command: CommandObject, bot: Bot):
    """Кого имеют в виду: ответ на сообщение, @юзернейм или ID. Возвращает (id, имя) или (None, None)."""
    if message.reply_to_message and message.reply_to_message.from_user and not message.reply_to_message.from_user.is_bot:
        u = message.reply_to_message.from_user
        return u.id, u.full_name
    arg = (command.args or "").split()
    if not arg:
        return None, None
    a = arg[0]
    if re.fullmatch(r"\d{5,}", a):
        return int(a), a
    found = await lookup_username(bot, a)
    if found:
        return found[0], found[1] or a
    return None, None


async def _roles_name(bot: Bot, uid: int) -> str:
    try:
        ch = await bot.get_chat(uid)
        return (f"@{ch.username}" if ch.username else ch.full_name or str(uid)) + f" ({uid})"
    except Exception:
        return str(uid)


def _roles_gate(message: Message, bot: Bot) -> bool:
    return bool(message.from_user) and _is_bot_owner(bot.id, message.from_user.id)


NEED_TARGET = ("Кого? Ответьте этой командой на сообщение человека, либо напишите @юзернейм или ID.\n"
               "Пример: /addadmin @username   (если бот ещё не видел человека — пусть напишет боту /start или используйте ID)")


@dp.message(Command("addadmin"))
async def cmd_addadmin(message: Message, command: CommandObject, bot: Bot):
    if not _roles_gate(message, bot):
        return
    uid, name = await _roles_target(message, command, bot)
    if not uid:
        return await message.answer(NEED_TARGET)
    cfg, r = CONFIGS[bot.id], roles_of(bot.id)
    if uid not in r["add_admin"]:
        r["add_admin"].append(uid)
    r["removed"] = [x for x in r["removed"] if x != uid]
    for key in ("admin_managers", "warn_managers"):
        if uid not in cfg.setdefault(key, []):
            cfg[key].append(uid)
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ {name} теперь админ бота: ему открыта панель /admin и варны.")
    try:
        await bot.send_message(uid, "✅ Вас назначили админом бота. Откройте панель командой /admin.")
    except Exception:
        pass


@dp.message(Command("deladmin"))
async def cmd_deladmin(message: Message, command: CommandObject, bot: Bot):
    if not _roles_gate(message, bot):
        return
    uid, name = await _roles_target(message, command, bot)
    if not uid:
        return await message.answer(NEED_TARGET)
    cfg, r = CONFIGS[bot.id], roles_of(bot.id)
    if uid == SUPER_ADMIN or uid in cfg.get("owners", []):
        return await message.answer("Это владелец. Снять владельца: /delowner (главного владельца снять нельзя).")
    r["add_admin"] = [x for x in r["add_admin"] if x != uid]
    if uid not in r["removed"]:
        r["removed"].append(uid)
    for key in ("admin_managers", "warn_managers"):
        cfg[key][:] = [x for x in cfg.get(key, []) if x != uid]
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ {name} больше не админ бота.")


@dp.message(Command("addowner"))
async def cmd_addowner(message: Message, command: CommandObject, bot: Bot):
    if not _roles_gate(message, bot):
        return
    uid, name = await _roles_target(message, command, bot)
    if not uid:
        return await message.answer(NEED_TARGET)
    cfg, r = CONFIGS[bot.id], roles_of(bot.id)
    if uid not in r["add_owner"]:
        r["add_owner"].append(uid)
    r["removed"] = [x for x in r["removed"] if x != uid]
    for key in ("owners", "admin_managers", "warn_managers"):
        if uid not in cfg.setdefault(key, []):
            cfg[key].append(uid)
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ {name} теперь владелец бота (полный доступ).")
    try:
        await bot.send_message(uid, "✅ Вас назначили владельцем бота. Панель — /admin, список команд — /info.")
    except Exception:
        pass


@dp.message(Command("delowner"))
async def cmd_delowner(message: Message, command: CommandObject, bot: Bot):
    if not _roles_gate(message, bot):
        return
    uid, name = await _roles_target(message, command, bot)
    if not uid:
        return await message.answer(NEED_TARGET)
    if uid == SUPER_ADMIN:
        return await message.answer("Главного владельца снять нельзя.")
    cfg, r = CONFIGS[bot.id], roles_of(bot.id)
    r["add_owner"] = [x for x in r["add_owner"] if x != uid]
    if uid not in r["removed"]:
        r["removed"].append(uid)
    for key in ("owners", "admin_managers", "warn_managers"):
        cfg[key][:] = [x for x in cfg.get(key, []) if x != uid]
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ {name} больше не владелец и не админ бота.")


# ===================== Агенты: назначение и связки игрок — агент =====================
# Агентом может стать любой: кто откликнулся под постом «Ищу агента» (кнопка «Предложить сотрудничество»),
# тот записывается в список агентов. Игрок выбирает агента кнопкой в личке. /noagent — расторгнуть.
AGENTS_FILE = "/data/bot_agents.json" if os.path.isdir("/data") else "bot_agents.json"
AGENTS = load_json(AGENTS_FILE)


def agents_of(bot_id: int) -> dict:
    r = AGENTS.setdefault(str(bot_id), {})
    r.setdefault("agents", {})   # uid агента -> {"name": ...}
    r.setdefault("clients", {})  # uid игрока -> uid агента
    return r


def agents_text(bot_id: int) -> str:
    store = agents_of(bot_id)
    lines = ["📇 Агенты", ""]
    if not store["agents"]:
        lines.append("Агентов пока нет.")
    for uid, a in store["agents"].items():
        clients = sum(1 for agent in store["clients"].values() if agent == uid)
        lines.append(f"• {a['name']} — игроков: {clients}")
    lines += ["", "Чтобы найти агента, отправьте заявку «Ищу агента» в меню. Агенты откликаются под её постом в канале.",
              "Расторгнуть связку с агентом: /noagent"]
    return "\n".join(lines)


def agent_offer_kb(player_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="🤝 Предложить сотрудничество", callback_data=f"agent_offer:{player_id}")]])


@dp.message(Command("noagent"))
async def cmd_noagent(message: Message, bot: Bot):
    store = agents_of(bot.id)
    agent = store["clients"].pop(str(message.from_user.id), None)
    if not agent:
        return await message.answer("У вас нет агента.")
    atomic_dump(AGENTS_FILE, AGENTS)
    name = store["agents"].get(agent, {}).get("name", agent)
    await message.answer(f"✅ Связка с агентом {name} расторгнута.")
    try:
        await bot.send_message(int(agent), f"ℹ️ Игрок {message.from_user.full_name} расторг связку с вами.")
    except Exception:
        pass


@dp.callback_query(F.data.startswith("agent_offer:"))
async def agent_offer(call: CallbackQuery, bot: Bot):
    store = agents_of(bot.id)
    me = str(call.from_user.id)
    player = call.data.split(":", 1)[1]
    if player == me:
        return await call.answer("Нельзя предложить сотрудничество самому себе.", show_alert=True)
    name = call.from_user.full_name
    store["agents"][me] = {"name": name}  # любой, кто откликнулся, становится агентом
    atomic_dump(AGENTS_FILE, AGENTS)
    try:
        await bot.send_message(
            int(player),
            f"🤝 Агент {name} предлагает сотрудничество. Если хотите работать с ним, выберите его:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text=f"✅ Выбрать {name}", callback_data=f"agent_pick:{me}")]]),
        )
    except Exception:
        return await call.answer("Не удалось написать игроку: он ещё не запускал бота.", show_alert=True)
    await call.answer("Предложение отправлено игроку")


@dp.callback_query(F.data.startswith("agent_pick:"))
async def agent_pick(call: CallbackQuery, bot: Bot):
    store = agents_of(bot.id)
    agent = call.data.split(":", 1)[1]
    me = str(call.from_user.id)
    if agent not in store["agents"]:
        return await call.answer("Этот агент больше не работает с ботом.", show_alert=True)
    store["clients"][me] = agent  # у игрока один агент: новый выбор заменяет старый
    atomic_dump(AGENTS_FILE, AGENTS)
    name = store["agents"][agent]["name"]
    await call.answer()
    await safe_edit(call.message, f"✅ Ваш агент: {name}. Расторгнуть связку можно командой /noagent.")
    try:
        await bot.send_message(int(agent), f"✅ Игрок {call.from_user.full_name} выбрал вас агентом.")
    except Exception:
        pass


@dp.message(Command("admins"))
async def cmd_admins(message: Message, bot: Bot):
    if not _roles_gate(message, bot):
        return
    cfg = CONFIGS[bot.id]
    owners = list(dict.fromkeys(cfg.get("owners", [])))
    admins = [u for u in dict.fromkeys(cfg.get("admin_managers", [])) if u not in owners]
    lines = ["👑 Владельцы:"] + [f"• {await _roles_name(bot, u)}" for u in owners]
    lines += ["", "🛠 Админы:"] + ([f"• {await _roles_name(bot, u)}" for u in admins] or ["• нет"])
    await message.answer("\n".join(lines))


@dp.message(Command("setchannel"))
async def cmd_setchannel(message: Message, command: CommandObject, bot: Bot):
    if not _roles_gate(message, bot):
        return
    arg = (command.args or "").strip()
    if not arg:
        return await message.answer("Формат: /setchannel @канал  (бот должен быть админом канала с правом публикации)")
    ch = arg if arg.lstrip("-").isdigit() else "@" + arg.lstrip("@")
    try:
        chat = await bot.get_chat(ch)
        cm = await bot.get_chat_member(chat.id, bot.id)
        if cm.status not in ("administrator", "creator"):
            return await message.answer("Бот не админ в этом канале. Сделайте его админом с правом публикации и повторите.")
    except Exception as e:
        return await message.answer(f"Не вижу такой канал: {str(e)[:80]}\nДобавьте бота админом и повторите.")
    CONFIGS[bot.id]["channel"] = ch
    roles_of(bot.id)["channel"] = ch
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ Канал публикации: {ch}")


@dp.message(Command("setchat"))
async def cmd_setchat(message: Message, bot: Bot):
    if not _roles_gate(message, bot):
        return
    if message.chat.type not in ("group", "supergroup"):
        return await message.answer("Напишите /setchat в той группе, которая должна стать группой админов (куда приходят заявки).")
    CONFIGS[bot.id]["admin_chat"] = message.chat.id
    roles_of(bot.id)["admin_chat"] = message.chat.id
    atomic_dump(ROLES_FILE, ROLES)
    await message.answer(f"✅ Эта группа теперь группа админов. Новые заявки будут приходить сюда. (ID {message.chat.id})")


@dp.message(Command("id"))
async def cmd_my_id(message: Message):
    if message.chat.type == "private":
        await message.answer(f"Ваш ID: {message.from_user.id}")
    else:
        await message.answer(f"Ваш ID: {message.from_user.id}\nID этой группы: {message.chat.id}")


@dp.message(Command("info"))
async def cmd_info(message: Message, bot: Bot):
    if not (message.from_user and panel_allowed(bot.id, message.from_user.id)):
        return
    cfg = CONFIGS[bot.id]
    await message.answer(
        f"ℹ️ {cfg.get('name')}\n"
        f"Канал: {cfg.get('channel')}\nГруппа админов: {cfg.get('admin_chat')}\n"
        f"Владельцев: {len(cfg.get('owners', []))} · админов: {len(cfg.get('admin_managers', []))}\n\n"
        "Команды владельца:\n"
        "/addadmin · /deladmin — назначить / снять админа (ответом, @юзернейм или ID)\n"
        "/noagent — расторгнуть связку игрока с агентом (агентов назначать не нужно)\n"
        "/addowner · /delowner — назначить / снять владельца\n"
        "/admins — список\n/setchannel @канал — куда публиковать\n/setchat — эта группа = группа админов\n"
        "/admin — панель\n/id — узнать свой ID, в группе — ID группы\n"
        "/statsday — статистика админов за сегодня (или /statsday 2026-12-11)\n"
        "/statsdebug — почему статистика игроков не считается (составы, база, матчи)\n"
        "/ai on | /ai off — включить/выключить ИИ: заявки вручную и без чтения статистики\n"
        "Статистика игроков (нужен бот-админ в канале и группе лиги):\n"
        "/playersimport — загрузить базу: строки «Игрок Позиция Голы Ассисты Сейвы Матчи»\n"
        "/matches (/delmatch №) — матчи, записанные лигой, и удаление ошибочного\n"
        "/mergeplayers Старый = Новый · /delplayer Ник — слить дубль ника или удалить игрока\n"
        "/delteam Команда — удалить состав · /resetstats да — стереть всю статистику игроков\n"
        "Таблица игроков: кнопка «📈 Статистика игроков» в меню или /players\n"
        f"Сборка: {BUILD_VERSION} · статистика игроков: {'вкл' if cfg.get('player_stats') else 'выкл'} · "
        f"кнопка в меню: {'есть' if 'menu_players_stats' in (mode_cfg(bot.id).get('order') or cfg.get('order', ORDER)) else 'НЕТ'}"
    )
# =====================================================================================


async def submit_saved_request(bot: Bot, data: dict, media_type=None, media_file_id=None):
    """Отправляет подготовленную заявку модераторам и связывает с ней одно фото/видео."""
    cfg = CONFIGS[bot.id]
    user_id = int(data["user_id"])
    kind = data["kind"]
    body = data["body"]
    req = get_req(bot.id, kind)
    user_full_name = data["full_name"]
    username = data["username"]
    html_mode = bool(data.get("body_html"))
    sender = f"{user_full_name} ({username}), ID {user_id}"
    admin_text = (
        f"📩 [{cfg['name']}] Заявка: {req['title']}\n"
        f"От: {html.escape(sender) if html_mode else sender}\n\n{body}"
    )
    mode = "HTML" if html_mode else None
    kb = card_kb(bot.id, user_id, kind)
    # Вложение и заявка приходят модератору одним сообщением (подпись + фото/видео).
    if media_file_id and len(admin_text) <= 1024:
        if media_type == "photo":
            admin_message = await bot.send_photo(
                cfg["admin_chat"], media_file_id, caption=admin_text, reply_markup=kb, parse_mode=mode
            )
        else:
            admin_message = await bot.send_video(
                cfg["admin_chat"], media_file_id, caption=admin_text, reply_markup=kb, parse_mode=mode
            )
        PENDING_MEDIA[(bot.id, cfg["admin_chat"], admin_message.message_id)] = (media_type, media_file_id)
    else:
        # Без вложения или если текст длиннее лимита подписи Telegram.
        admin_message = await bot.send_message(cfg["admin_chat"], admin_text, reply_markup=kb, parse_mode=mode)
        if media_file_id:
            PENDING_MEDIA[(bot.id, cfg["admin_chat"], admin_message.message_id)] = (media_type, media_file_id)
            if media_type == "photo":
                await bot.send_photo(cfg["admin_chat"], media_file_id)
            else:
                await bot.send_video(cfg["admin_chat"], media_file_id)


@dp.message(Form.text, F.text)
async def receive_request(message: Message, state: FSMContext, bot: Bot):
    cfg = CONFIGS[bot.id]
    if feature_enabled(bot.id) and is_blacklisted(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Вам запрещено подавать заявки.")
    if not is_open(bot_id=bot.id):
        await state.clear()
        return await message.answer(CLOSED_TEXT, reply_markup=back_menu())
    left = cooldown_left(bot.id, message.from_user.id)
    if left:
        return await message.answer(f"⏳ Подождите {left} сек. перед следующей заявкой и отправьте её ещё раз.")
    data = await state.get_data()
    kind = data["kind"]
    req = get_req(bot.id, kind)
    user = message.from_user

    # TM Classic Football: последовательная анкета свободного агента.
    if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "free" and data.get("classic_step") in ("nick", "activity"):
        if not user.username:
            return await message.answer(NEED_USERNAME)
        value = message.text.strip()
        if not value:
            return await message.answer("Пустое поле. Отправьте ответ текстом.")
        if data.get("classic_step") == "nick":
            await state.update_data(classic_nick=value, classic_step="activity")
            return await message.answer("🔥 Укажите свой актив (например, 8/10):", reply_markup=back_menu())
        team = data.get("classic_team", "не указан")
        pos = data.get("pos", "не указана")
        nick = data.get("classic_nick", "не указан")
        body = (
            "👤 Свободный агент ! ⚡️\n\n"
            f"🏆 Основа: {team}\n"
            f"⚔️ {nick} - ищет клуб\n"
            f"📍 Позиция: {pos}\n"
            f"🎮 Платформа: {data.get('plat', 'не указана')}\n"
            f"🔥 Актив: {value}\n\n"
            f"📞Юзернейм: @{user.username}"
        )
        await state.update_data(body=body, body_html=False, urgent=False, user_id=user.id,
                                full_name=user.full_name, username=f"@{user.username}")
        await state.set_state(Form.media)
        kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="Пропустить", callback_data="skip_media")]])
        return await message.answer("📎 Можете отправить одно фото или видео к заявке либо нажать «Пропустить».", reply_markup=kb)

    if req["fields"]:
        if not user.username and not CONFIGS[bot.id].get("no_username"):
            return await message.answer(
                "Чтобы подать заявку, установите username в настройках Telegram "
                "(Настройки → Имя пользователя) и отправьте заявку ещё раз."
            )
        fields = active_fields(bot.id, kind, data)
        if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "club" and data.get("club_mode_code") == "free":
            fields = [("Ник", "nick"), ("В какой клуб", "new")]
        step_mode = step_by_step(bot.id, kind)
        if step_mode:
            idx = data.get("step_idx", 0)
            key = fields[idx][1]
            value = message.text.strip()
            if key.startswith("opt_") and value == "-":
                value = ""
            if not value:
                return await message.answer("Пустое поле. Отправьте ответ текстом.")
            step_values = {**(data.get("step_values") or {}), key: value}
            step_ent = {**(data.get("step_entities") or {}), key: tm_ents(message.entities)}
            if idx + 1 < len(fields):
                await state.update_data(step_values=step_values, step_entities=step_ent)
                return await ask_step(message, state, fields, idx + 1)
            values = step_values
            ents_by_key = step_ent
        else:
            values = parse_fields(message.text, fields)
            ents_by_key = {key: tm_ents(message.entities) for key in values}
        if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "club" and data.get("club_mode_code") == "free":
            values["old"] = "Свободный агент"
        for k in ("pos", "plat"):  # значения, выбранные кнопками
            if data.get(k) and not any(key == k for _, key in fields) and any(key == k for _, key in req["fields"]):
                values[k] = data[k]
        missing = [label for label, key in fields if not values[key] and not key.startswith("opt_")]
        if missing:
            return await message.answer(
                "Не заполнены поля: " + ", ".join(missing) + ".\n"
                "Отправьте заявку заново по шаблону."
            )
        premium = {}
        if bot_mode(bot.id) != "wc":      # в режиме ЧМ добавляются флаги, смещения эмодзи сместились бы
            for _, key in fields:
                if values.get(key):
                    base = values[key] if step_mode else (message.text or "")
                    html_value = tm_premium_value(base, values[key], ents_by_key.get(key) or [])
                    if html_value != values[key]:
                        premium[key] = html_value
        html_mode = bool(premium)
        if bot_mode(bot.id) == "wc":
            for k in ("country", "old", "new"):
                if values.get(k):
                    values[k] = with_flag(values[k])
        fmt = {}
        for k, v in values.items():
            html_v = premium.get(k) or (html.escape(v) if html_mode else v)
            prefix = OPTIONAL_PREFIX.get(k)
            fmt[k] = (f"\n{prefix}{html_v}" if html_v else "") if prefix else html_v
        body = req["post"].format(**fmt)
        if bot.id == CLASSIC_FOOTBALL_BOT_ID and kind == "club":
            data_now = await state.get_data()
            prefix = (f"🏆 Основа: {data_now.get('club_team', 'не указана')}\n"
                      f"🔁 Тип перехода: {data_now.get('club_mode', 'не указан')}\n\n")
            body = prefix + body
        if kind not in CONFIGS.get(bot.id, {}).get("no_username_kinds", ()):
            body += f"\n\n📞Юзернейм: @{user.username}"
        if kind == "transfer" and cfg.get("agents"):
            store = agents_of(bot.id)
            agent = store["clients"].get(str(user.id))
            if agent and agent in store["agents"]:
                agent_name = store["agents"][agent]["name"]
                body += f"\n🧑‍💼 Агент: {html.escape(agent_name) if html_mode else agent_name}"
    elif req["post"]:
        if not user.username:
            return await message.answer(NEED_USERNAME)
        html_text = tm_premium_value(message.text, message.text, tm_ents(message.entities))
        html_mode = html_text != message.text
        body = req["post"].format(text=html_text)
        body += f"\n\n📞Юзернейм: @{user.username}"
    else:
        html_text = tm_premium_value(message.text, message.text, tm_ents(message.entities))
        html_mode = html_text != message.text
        body = html_text

    await state.update_data(
        body=body,
        body_html=html_mode,
        step_entities={},
        urgent=False,
        user_id=user.id,
        full_name=user.full_name,
        username=f"@{user.username}" if user.username else "без username",
    )
    await state.set_state(Form.media)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="Пропустить", callback_data="skip_media")
    ]])
    await message.answer(
        cfg.get("media_prompt")
        or "📎 Теперь отправьте одно фото или одно видео к заявке.\n"
           "Если вложение не нужно, нажмите «Пропустить».",
        reply_markup=kb,
    )


@dp.message(Form.media, F.photo)
async def receive_request_photo(message: Message, state: FSMContext, bot: Bot):
    if feature_enabled(bot.id) and is_blacklisted(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Вам запрещено подавать заявки.")
    if not is_open(bot_id=bot.id):
        await state.clear()
        return await message.answer(CLOSED_TEXT, reply_markup=back_menu())
    ukey = (bot.id, message.from_user.id)
    if ukey in SUBMITTING:
        return
    SUBMITTING.add(ukey)
    try:
        data = await state.get_data()
        if not data.get("body"):
            await state.clear()
            return await message.answer("Заявка устарела. Начните заново через меню.", reply_markup=back_menu())
        if feature_enabled(bot.id):
            await state.update_data(draft_media_type="photo", draft_media_id=message.photo[-1].file_id)
            await show_request_preview(message, state, bot)
        else:
            await submit_saved_request(bot, data, "photo", message.photo[-1].file_id)
            LAST_SUBMIT[(bot.id, message.from_user.id)] = time.monotonic()
            await state.clear()
            await message.answer("✅ Заявка с фото отправлена, ожидайте ответа.", reply_markup=back_menu())
    finally:
        SUBMITTING.discard(ukey)


@dp.message(Form.media, F.video)
async def receive_request_video(message: Message, state: FSMContext, bot: Bot):
    if feature_enabled(bot.id) and is_blacklisted(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Вам запрещено подавать заявки.")
    if not is_open(bot_id=bot.id):
        await state.clear()
        return await message.answer(CLOSED_TEXT, reply_markup=back_menu())
    ukey = (bot.id, message.from_user.id)
    if ukey in SUBMITTING:
        return
    SUBMITTING.add(ukey)
    try:
        data = await state.get_data()
        if not data.get("body"):
            await state.clear()
            return await message.answer("Заявка устарела. Начните заново через меню.", reply_markup=back_menu())
        if feature_enabled(bot.id):
            await state.update_data(draft_media_type="video", draft_media_id=message.video.file_id)
            await show_request_preview(message, state, bot)
        else:
            await submit_saved_request(bot, data, "video", message.video.file_id)
            LAST_SUBMIT[(bot.id, message.from_user.id)] = time.monotonic()
            await state.clear()
            await message.answer("✅ Заявка с видео отправлена, ожидайте ответа.", reply_markup=back_menu())
    finally:
        SUBMITTING.discard(ukey)


@dp.message(Form.media, F.chat.type == "private")
async def receive_request_wrong_media(message: Message):
    await message.answer(
        "Отправьте одно фото или одно видео (не файлом) либо нажмите «Пропустить» под предыдущим сообщением."
    )


def app_keyboard(bot_id: int):
    """Кнопка приложения под полем ввода: только такая кнопка умеет присылать заявку боту (sendData)."""
    url = CONFIGS[bot_id].get("webapp_url")
    if not url:
        return None
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text="📱 Приложение", web_app=WebAppInfo(url=url))]],
                               resize_keyboard=True)


@dp.message(F.web_app_data)
async def receive_web_app_request(message: Message, bot: Bot):
    """Заявка из Mini App: приложение присылает JSON через sendData; дальше те же проверки и отправка, что в боте."""
    cfg = CONFIGS[bot.id]
    user = message.from_user
    if feature_enabled(bot.id) and is_blacklisted(bot.id, user.id):
        return await message.answer("⛔ Вам запрещено подавать заявки.")
    if not is_open(bot_id=bot.id):
        return await message.answer(CLOSED_TEXT, reply_markup=main_menu(bot.id))
    left = cooldown_left(bot.id, user.id)
    if left:
        return await message.answer(f"⏳ Подождите {left} сек. перед следующей заявкой.")
    try:
        payload = json.loads(message.web_app_data.data)
    except (ValueError, TypeError):
        return await message.answer("Не удалось прочитать заявку из приложения. Попробуйте ещё раз.")
    kind = payload.get("kind")
    if kind not in REQUESTS or not get_req(bot.id, kind).get("post"):
        return await message.answer("Этот тип заявки в боте не принимается.", reply_markup=main_menu(bot.id))
    if not user.username and not cfg.get("no_username"):
        return await message.answer(NEED_USERNAME)
    req = get_req(bot.id, kind)
    fields = payload.get("fields") or {}
    values = {str(k): str(v).strip()[:500] for k, v in fields.items()}
    required = [(label, key) for label, key in (req["fields"] or [("Текст", "text")]) if not key.startswith("opt_")]
    missing = [label for label, key in required if not values.get(key)]
    if missing:
        return await message.answer("Не заполнены поля: " + ", ".join(missing) + ".")
    try:
        body = req["post"].format(**values)
    except KeyError:
        return await message.answer("Заявка не совпадает с шаблоном бота. Попробуйте ещё раз.")
    if kind not in cfg.get("no_username_kinds", ()):
        body += f"\n\n📞Юзернейм: @{user.username}"
    if kind == "transfer" and cfg.get("agents"):
        store = agents_of(bot.id)
        agent = store["clients"].get(str(user.id))
        if agent and agent in store["agents"]:
            body += f"\n🧑‍💼 Агент: {store['agents'][agent]['name']}"
    ukey = (bot.id, user.id)
    if ukey in SUBMITTING:
        return
    SUBMITTING.add(ukey)
    try:
        await submit_saved_request(bot, {
            "body": body, "urgent": False, "user_id": user.id, "full_name": user.full_name,
            "username": f"@{user.username}" if user.username else "без username", "kind": kind,
        })
        LAST_SUBMIT[(bot.id, user.id)] = time.monotonic()
    except Exception:
        logging.exception("Не удалось отправить заявку из Mini App")
        return await message.answer("Не удалось отправить заявку. Попробуйте ещё раз.")
    finally:
        SUBMITTING.discard(ukey)
    await message.answer("✅ Заявка отправлена, ожидайте ответа.", reply_markup=main_menu(bot.id))


@dp.callback_query(F.data == "skip_media")
async def skip_request_media(call: CallbackQuery, state: FSMContext, bot: Bot):
    if feature_enabled(bot.id) and is_blacklisted(bot.id, call.from_user.id):
        await state.clear()
        return await call.answer("⛔ Вам запрещено подавать заявки.", show_alert=True)
    if not is_open(bot_id=bot.id):
        await state.clear()
        return await call.answer(CLOSED_TEXT, show_alert=True)
    ukey = (bot.id, call.from_user.id)
    if ukey in SUBMITTING:
        return await call.answer()
    data = await state.get_data()
    if not data.get("body") or not data.get("kind"):
        await state.clear()
        return await call.answer("Заявка устарела. Начните заново через меню.", show_alert=True)
    if feature_enabled(bot.id):
        await state.update_data(draft_media_type=None, draft_media_id=None)
        await call.answer()
        await show_request_preview(call.message, state, bot)
    else:
        SUBMITTING.add(ukey)
        try:
            await submit_saved_request(bot, data)
            LAST_SUBMIT[(bot.id, call.from_user.id)] = time.monotonic()
            await state.clear()
        except Exception:
            logging.exception("Не удалось отправить заявку без вложения в группу администраторов")
            return await call.answer("Не удалось отправить заявку. Попробуйте ещё раз.", show_alert=True)
        finally:
            SUBMITTING.discard(ukey)
        await call.answer("Заявка отправлена")
        try:
            await safe_edit(call.message, "✅ Заявка отправлена, ожидайте ответа.", reply_markup=back_menu())
        except Exception:
            await bot.send_message(call.from_user.id, "✅ Заявка отправлена, ожидайте ответа.", reply_markup=back_menu())


@dp.callback_query(F.data.startswith("acc:"))
async def accept(call: CallbackQuery, state: FSMContext, bot: Bot):
    cfg = CONFIGS[bot.id]
    if call.message.chat.id != cfg["admin_chat"]:
        return await call.answer()
    key = (bot.id, call.message.chat.id, call.message.message_id)
    if key in PROCESSED:
        return await call.answer("Эту заявку уже обработал другой админ", show_alert=True)
    PROCESSED.add(key)
    await call.answer("Принято")
    add_stat(bot.id, call.from_user, "acc")
    _, user_id, kind = call.data.split(":")
    CURRENT_USER_ID.set(int(user_id))  # названия и шаблоны — в режиме заявителя
    original = call.message.text or call.message.caption or ""
    body = original.split("\n\n", 1)[1] if "\n\n" in original else original
    media = PENDING_MEDIA.get(key)
    if not media:  # после перезапуска бота память пуста: берём вложение из самого сообщения
        if call.message.photo:
            media = ("photo", call.message.photo[-1].file_id)
        elif call.message.video:
            media = ("video", call.message.video.file_id)

    async def publish():
        if get_req(bot.id, kind)["post"] and cfg["channel"]:
            try:
                text, mode = prepare(bot.id, body)
                # под постом «Ищу агента» — кнопка для агентов (нужен user_id игрока)
                kb = agent_offer_kb(int(user_id)) if kind == "agent_search" and cfg.get("agents") else None
                sent_ids = []
                if media:
                    media_type, media_file_id = media
                    send = bot.send_photo if media_type == "photo" else bot.send_video
                    if len(text) <= CAPTION_LIMIT:
                        sent_ids.append((await send(cfg["channel"], media_file_id, caption=text, parse_mode=mode, reply_markup=kb)).message_id)
                    else:
                        # текст не влезает в подпись: вложение и текст отдельными сообщениями
                        sent_ids.append((await send(cfg["channel"], media_file_id)).message_id)
                        sent_ids.append((await bot.send_message(cfg["channel"], text, parse_mode=mode, reply_markup=kb)).message_id)
                else:
                    sent_ids.append((await bot.send_message(cfg["channel"], text, parse_mode=mode, reply_markup=kb)).message_id)
                PUBLISHED[key] = {"chat": cfg["channel"], "ids": sent_ids}
            except Exception as e:
                await call.message.answer(f"⚠️ Не удалось опубликовать в {cfg['channel']}: {e}")

    async def notify():
        text = f"✅ Ваша заявка «{title_of(kind, bot.id)}» принята."
        if cfg.get("show_admin", True):
            text += f"\nЗаявку принял: {call.from_user.full_name}"
        try:
            await bot.send_message(int(user_id), text)
        except Exception:
            pass

    async def edit_admin_message():
        tail = f"\n\n✅ Принято: {call.from_user.full_name}"
        if call.message.photo or call.message.video:
            await call.message.edit_caption(caption=fit_caption(original, tail), reply_markup=None)
        else:
            await safe_edit(call.message, original + tail, reply_markup=None)

    if kind == "support" and cfg.get("support_reply"):
        # Тех. поддержка: админ обязан написать, как решить проблему; ответ уйдёт пользователю
        try:
            await edit_admin_message()
        except Exception:
            logging.exception("Не удалось обновить сообщение тех. поддержки")
        PENDING_MEDIA.pop(key, None)
        await call.message.answer(
            f"{call.from_user.full_name}, напишите объяснение, как решить проблему, следующим сообщением. "
            "Я отправлю его пользователю."
        )
        await state.set_state(Form.solution)
        await state.update_data(sol_user_id=int(user_id), sol_chat_id=call.message.chat.id)
        return

    # В gather передаём именно корутины, а не объекты методов Telegram API
    results = await asyncio.gather(
        edit_admin_message(),
        publish(),
        notify(),
        return_exceptions=True,
    )
    for r in results:
        if isinstance(r, Exception):
            logging.error("Ошибка при принятии заявки: %r", r)
    if key in PUBLISHED:
        try:
            await call.message.answer(
                f"✅ Заявка опубликована в {cfg['channel']}.",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="↩️ Отменить публикацию", callback_data=f"unpub:{bot.id}:{key[2]}")]]),
            )
        except Exception:
            logging.exception("Не удалось показать кнопку отмены публикации")
    PENDING_MEDIA.pop(key, None)


@dp.message(Form.solution, F.text)
async def receive_solution(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    # Ответом считается следующее текстовое сообщение того админа, который принял обращение, в той же группе
    if message.chat.id != data.get("sol_chat_id") or (message.text or "").startswith("/"):
        raise SkipHandler
    cfg = CONFIGS[bot.id]
    text = f"🛠 Ответ тех. поддержки на ваше обращение:\n\n{message.text[:3500]}"
    if cfg.get("show_admin", True):
        text += f"\n\nОтвечал: {message.from_user.full_name}"
    try:
        await bot.send_message(data["sol_user_id"], text)
        status = "✅ Ответ отправлен пользователю."
    except Exception:
        status = "⚠️ Не удалось отправить пользователю (возможно, он заблокировал бота)."
    await state.clear()
    await message.answer(status)


@dp.callback_query(F.data.startswith("rej:"))
async def reject(call: CallbackQuery, state: FSMContext, bot: Bot):
    if call.message.chat.id != CONFIGS[bot.id]["admin_chat"]:
        return await call.answer()
    key = (bot.id, call.message.chat.id, call.message.message_id)
    if key in PROCESSED:
        return await call.answer("Эту заявку уже обработал другой админ", show_alert=True)
    PROCESSED.add(key)
    await call.answer()
    _, user_id, kind = call.data.split(":")
    original = call.message.text or call.message.caption or ""

    await state.set_state(Form.reason)
    await state.update_data(
        user_id=int(user_id),
        kind=kind,
        admin_msg_id=call.message.message_id,
        admin_chat_id=call.message.chat.id,
        admin_text=original,
        admin_has_media=bool(call.message.photo or call.message.video),
    )
    PENDING_MEDIA.pop(key, None)
    tail = f"\n\n⏳ Отклоняет: {call.from_user.full_name}"
    try:
        if call.message.photo or call.message.video:
            await call.message.edit_caption(caption=fit_caption(original, tail), reply_markup=None)
        else:
            await safe_edit(call.message, original + tail, reply_markup=None)
    except Exception:
        logging.exception("Не удалось обновить сообщение при отклонении заявки")
    prompt = await call.message.answer(
        f"{call.from_user.full_name}, напишите причину отказа следующим сообщением."
    )
    await state.update_data(reason_prompt_id=prompt.message_id)


@dp.message(Form.reason, F.text)
async def receive_reason(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    # Причиной считается следующее текстовое сообщение того админа, который нажал «Отклонить»
    # (состояние хранится отдельно для каждого админа), в той же группе. Ответ-реплаем писать не обязательно.
    if message.chat.id != data.get("admin_chat_id") or (message.text or "").startswith("/"):
        raise SkipHandler
    kind = data["kind"]
    add_stat(bot.id, message.from_user, "rej")
    try:
        CURRENT_USER_ID.set(int(data["user_id"]))  # название заявки — в режиме заявителя
    except Exception:
        pass
    try:
        await bot.send_message(
            data["user_id"],
            f"❌ Ваша заявка «{title_of(kind, bot.id)}» отклонена.\nПричина: {message.text}",
        )
        status = "Отправлено пользователю."
    except Exception:
        status = "Не удалось отправить пользователю (возможно, он заблокировал бота)."

    tail = (
        f"\n\n❌ Отклонено: {message.from_user.full_name}"
        f"\nПричина: {message.text}\n\n📩 {status}"
    )
    updated = data["admin_text"] + tail
    caption_text = fit_caption(data["admin_text"], tail)
    admin_chat_id = data.get("admin_chat_id", message.chat.id)
    try:
        if data.get("admin_has_media"):
            await bot.edit_message_caption(
                chat_id=admin_chat_id,
                message_id=data["admin_msg_id"],
                caption=caption_text,
                reply_markup=None,
            )
        else:
            await bot.edit_message_text(
                chat_id=admin_chat_id,
                message_id=data["admin_msg_id"],
                text=updated,
                reply_markup=None,
            )
    except Exception:
        logging.exception("Не удалось обновить статус отклонённой заявки в админ-чате")
        # исходное сообщение не отредактировалось: пишем итог отдельным сообщением, чтобы не висело «Отклоняет»
        await message.answer(
            f"❌ Отклонено: {message.from_user.full_name}\nПричина: {message.text}\n\n📩 {status}"
        )
    else:
        await message.answer(status)
    await state.clear()


def is_stats_chat(message: Message, bot: Bot) -> bool:
    """Только группа админов бота, у которого включено message_stats."""
    cfg = CONFIGS.get(bot.id, {})
    return (
        bool(cfg.get("message_stats"))
        and message.chat.id == cfg.get("admin_chat")
        and message.from_user is not None
        and not message.from_user.is_bot
    )


TM_AI_KEY = os.environ.get("LEAGUE_AI_KEY") or "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJlbnYiOiJwcm9kdWN0aW9uIiwia2lsb1VzZXJJZCI6IjFlMjZhNzY3LTVhNTItNDdmYy05MmQ3LTQyMWM0OWE0NDlhNCIsImFwaVRva2VuUGVwcGVyIjpudWxsLCJ2ZXJzaW9uIjozLCJpYXQiOjE3OTUyODUxODksImV4cCI6MTk1Mjk2NTE4OX0.C3LE2EaATOcHIk_7xPX2P2JjeW405NbZt9T9odkloos"
TM_AI_MODEL = os.environ.get("LEAGUE_AI_MODEL") or "nvidia/nemotron-3.5-super-vl:free"
TM_AI_URL = "https://ai-gateway.kilo.ai/api/v1/chat/completions"
TM_AI_MIN_CONF = 0.8
TM_AI_FILE = "/data/tm_ai.json" if os.path.isdir("/data") else "tm_ai.json"
TM_AI_SETTINGS = load_json(TM_AI_FILE)   # {"on": true/false} — выключатель ИИ для заявок и статистики


def tm_ai_on(bot_id: int = None) -> bool:
    """Включён ли ИИ для заявок и статистики. Выключить: /ai off, LEAGUE_AI_OFF=1 или "no_ai": true у бота."""
    if os.environ.get("LEAGUE_AI_OFF", "").strip().lower() in ("1", "on", "true", "yes", "да"):
        return False
    if bot_id is not None and CONFIGS.get(bot_id, {}).get("no_ai"):
        return False
    return bool(TM_AI_SETTINGS.get("on", True))


@dp.message(Command("ai"), F.chat.type == "private")
async def cmd_ai_toggle(message: Message, command: CommandObject, bot: Bot):
    """Включить/выключить ИИ: /ai on | /ai off | /ai (статус). Без ИИ бот не читает заявки и статистику."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    arg = (command.args or "").strip().lower()
    if arg in ("off", "выкл", "0", "нет", "no"):
        TM_AI_SETTINGS["on"] = False
        atomic_dump(TM_AI_FILE, TM_AI_SETTINGS)
        return await message.answer("⛔ ИИ выключен: заявки заполняются вручную, статистика не читается. Включить: /ai on")
    if arg in ("on", "вкл", "1", "да", "yes"):
        TM_AI_SETTINGS["on"] = True
        atomic_dump(TM_AI_FILE, TM_AI_SETTINGS)
        return await message.answer("✅ ИИ включён: заявки и статистика читаются автоматически. Выключить: /ai off")
    key = "есть" if TM_AI_KEY else "НЕТ"
    await message.answer(
        f"🤖 ИИ сейчас: {'включён' if tm_ai_on(bot.id) else 'ВЫКЛЮЧЕН'}\n"
        f"Ключ: {key} · модель: {TM_AI_MODEL} · порог уверенности: {TM_AI_MIN_CONF}\n\n"
        "Включить/выключить: /ai on, /ai off\n"
        "Совсем без ИИ: оставьте /ai off или задайте переменную LEAGUE_AI_OFF=1 (тогда ИИ выключен для всех ботов).\n"
        "Или в конфиге бота: \"no_ai\": true."
    )
TM_WINDOW = 6 * 3600          # сообщения об одном матче связываем в пределах 6 часов
TM_MAX_LOG = 40
_TM_TASKS = set()


def _tm_int(v, top=99):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= top else None


def _tm_conf(obj) -> float:
    try:
        return float(obj.get("confidence") or 0)
    except (TypeError, ValueError):
        return 0.0


def tm_roster_pick(roster: dict, nick: str):
    """Ник из состава: точный, иначе единственный похожий (опечатка в тексте). None — нет такого."""
    n = str(nick).strip().lower().lstrip("@")
    if n in roster:
        return roster[n]
    hits = [v for v in roster.values() if tm_similar_nicks(v, nick)]
    return hits[0] if len(hits) == 1 else None


def tm_check(st: dict, a, b, obj: dict) -> dict:
    """Проверка разбора ИИ правилами: обе команды с составами, ники только из составов, голы = счёт."""
    if not a or not b or a == b:
        miss = [str(obj.get(k) or "?") for k, key in (("team_a", a), ("team_b", b)) if not key]
        err = ("нет состава команды «" + "», «".join(miss) + "»") if miss else "не понял, какие команды играли"
        return {"ok": False, "errors": [err], "goals": {}, "assists": {}, "saves": {}}
    roster = {}
    for key in (a, b):
        for _, nick in st["squads"][key]["players"]:
            if not tm_is_username(nick):
                roster[nick.lower().lstrip("@")] = nick
    errors = []
    res = {"sa": _tm_int(obj.get("sa")), "sb": _tm_int(obj.get("sb")), "roster": list(dict.fromkeys(roster.values()))}
    for field in ("goals", "assists", "saves"):
        raw = obj.get(field) or {}
        if isinstance(raw, list):   # [["ник", число]]
            raw = {str(x[0]): x[1] for x in raw if isinstance(x, (list, tuple)) and len(x) == 2}
        out = {}
        for nick, n in (raw.items() if isinstance(raw, dict) else []):
            name = tm_roster_pick(roster, nick)
            cnt = _tm_int(n, 50)
            if not name:
                if not tm_is_username(nick):      # юзернеймы в статистике не считаем
                    errors.append(f"«{nick}» нет в составах")
            elif cnt is None:
                errors.append(f"странное число у «{nick}»")
            elif cnt:
                out[name] = out.get(name, 0) + cnt
        res[field] = out
    goals, assists = sum(res["goals"].values()), sum(res["assists"].values())
    if res["sa"] is not None and res["sb"] is not None:
        if goals != res["sa"] + res["sb"]:
            errors.append(f"голов у игроков {goals}, а счёт {res['sa']}:{res['sb']}")
    if assists > goals:
        errors.append("ассистов больше, чем голов")
    res["ok"], res["errors"] = not errors, errors
    return res


def tm_prompt(st: dict, log: list, new_text) -> str:
    squads = {v["name"]: [n for _, n in v["players"]] for v in st["squads"].values()}
    parts = ["Ты ведёшь статистику футбольной лиги по сообщениям из Telegram (канал и группа лиги).",
             "Команды и составы (ники ровно как в составах): " + json.dumps(squads, ensure_ascii=False)]
    if log:
        parts.append("Уже известные сообщения текущего матча, по порядку:\n" + "\n---\n".join(log))
    if new_text is not None:
        parts.append("Новое сообщение:\n" + new_text)
    parts.append(
        "Посчитай ИТОГ матча на данный момент по ВСЕМ сообщениям этого матча вместе"
        + (" (если новое сообщение про тот же матч; если про другой — только по новому)." if log and new_text is not None else ".")
        + " Если приложен скриншот — прочитай с него команды, счёт, фамилии и голы; текст важнее фото, при расхождении"
        " верни то, что видно на фото, и снизь уверенность. Одно и то же событие могли написать несколько раз"
        " (в канале и в группе, повтор) — не считай повторы дважды;"
        " исправление заменяет прежнюю запись. «Неймар 2» или «Неймар x2» — это 2. Игроков, которых нет в составах,"
        " не добавляй. Если ник написан с опечаткой, но явно про игрока из состава — верни ник из состава."
        " Не выдумывай того, чего нет в тексте или на фото.\n"
        'Ответь ТОЛЬКО JSON: {"about_match": true, "same": true, "team_a": "команда из списка", "team_b": "команда из списка", '
        '"sa": 0, "sb": 0, "final": false, "goals": {"ник": 1}, "assists": {"ник": 1}, "saves": {"ник": 1}, "confidence": 0.9}\n'
        "about_match — сообщение про матч (счёт, гол, ассист, сейв), а не болтовня. same — новое сообщение про тот же матч,"
        " что и известные. sa/sb — счёт команд team_a/team_b (null, если неизвестен). final — матч закончен."
        " Если не уверен — confidence ниже 0.8."
    )
    return "\n\n".join(parts)


async def tm_ai(prompt: str, image_b64: str = ""):
    """Запрос к ИИ (две попытки). image_b64 — скриншот счёта. dict или None. Выключен: /ai off — None."""
    if not tm_ai_on():
        return None
    import aiohttp
    content = ([{"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
               if image_b64 else prompt)
    body = {"model": TM_AI_MODEL, "temperature": 0, "max_tokens": 800, "messages": [{"role": "user", "content": content}]}
    for attempt in range(2):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as sess:
                async with sess.post(TM_AI_URL, json=body, headers={"Authorization": f"Bearer {TM_AI_KEY}"}) as r:
                    data = await r.json(content_type=None)
            content = data["choices"][0]["message"]["content"] or ""
            a, b = content.find("{"), content.rfind("}")
            obj = json.loads(content[a:b + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            logging.warning("ИИ статистики не ответил (попытка %s)", attempt + 1, exc_info=True)
        await asyncio.sleep(2)
    return None


async def tm_ai_pick_nick(nick: str, names: list):
    """ИИ решает, какой из известных ников — тот же игрок (опечатка, регистр, латиница/кириллица)."""
    prompt = (
        "Ты сверяешь ники футболистов одной лиги. Написали ник: " + json.dumps(nick, ensure_ascii=False)
        + "\nУже известные ники: " + json.dumps(names, ensure_ascii=False)
        + "\nЭто тот же игрок или другой? Отвечай ТОЛЬКО JSON: {\"same\": \"ник из известных или null\", \"confidence\": 0..1}."
        " same — только если это точно один и тот же человек: опечатка, другой регистр, пробелы, латиница вместо кириллицы."
        " Разные люди, даже с похожими никами, — same: null."
    )
    obj = await tm_ai(prompt)
    if not obj or _tm_conf(obj) < TM_AI_MIN_CONF:
        return None
    same = obj.get("same")
    return same if same in names else None


async def tm_resolve_key(st: dict, nick: str):
    """Ключ игрока с учётом похожих ников: точный, единственный похожий, иначе ИИ среди похожих."""
    key = tm_lookup_key(st, nick)
    if key:
        return key
    hits = tm_similar_keys(st, nick)
    if len(hits) > 1:
        chosen = await tm_ai_pick_nick(nick, [st["players"][k].get("name") or k for k in hits])
        return next((k for k in hits if (st["players"][k].get("name") or k) == chosen), None)
    return None


def _tm_log(rec: dict) -> list:
    return list(rec["msgs"].values())[-TM_MAX_LOG:]


def _tm_apply(st: dict, rec: dict, obj: dict):
    rec["a"] = tm_find_team(st, obj.get("team_a")) or rec.get("a")
    rec["b"] = tm_find_team(st, obj.get("team_b")) or rec.get("b")
    for k, nk in (("a", "an"), ("b", "bn")):
        rec[nk] = st["squads"][rec[k]]["name"] if rec.get(k) in st["squads"] else str(obj.get("team_" + k) or "?")
    rec["res"] = tm_check(st, rec.get("a"), rec.get("b"), obj)
    rec["final"] = bool(rec.get("final") or obj.get("final"))


async def tm_report(bot: Bot, rec: dict, link: str = ""):
    """Итог матча — коротко в группу админов бота (повторно только если что-то изменилось)."""
    res = rec.get("res") or {}
    sig = json.dumps(res, sort_keys=True, ensure_ascii=False)
    if rec.get("reported") == sig:
        return
    rec["reported"] = sig
    score = f" {res['sa']}:{res['sb']} " if res.get("sa") is not None and res.get("sb") is not None else " — "
    title = f"{rec.get('an', '?')}{score}{rec.get('bn', '?')}"
    if res.get("ok"):
        text = f"📊 Матч записан в статистику: {title}\n⚽ Голы: " + (", ".join(f"{n} {c}" for n, c in res["goals"].items()) or "нет")
        if res["assists"]:
            text += "\n🅰️ Ассисты: " + ", ".join(f"{n} {c}" for n, c in res["assists"].items())
        if res["saves"]:
            text += "\n🧤 Сейвы: " + ", ".join(f"{n} {c}" for n, c in res["saves"].items())
    else:
        text = f"⚠️ Матч {title} не записан в статистику: " + "; ".join(res.get("errors") or ["не понял сообщение"]) + "."
    text += f"\n№ {rec.get('n')} (/matches)" + (f"\n{link}" if link else "")
    try:
        await bot.send_message(CONFIGS[bot.id]["admin_chat"], text, disable_web_page_preview=True)
    except Exception:
        logging.exception("Не удалось отправить итог матча в группу админов")


async def tm_on_text(bot: Bot, chat_id: int, msg_id: int, text: str, link: str = "", image: str = ""):
    """Сообщение или скриншот из канала/группы лиги: состав — сохранить; про матч — ИИ, проверки, статистика."""
    if not tm_ai_on(bot.id):      # ИИ выключен: заявки и статистику не читаем
        return
    TM_STATS_BOT.set(bot.id)       # в фоновой задаче свой контекст: id бота для своего файла статистики
    text = tm_fix_mojibake(text)
    if (not text and not image) or len(text) > 3000:
        return
    try:
        squad = tm_parse_squad(text) if text else None
        if squad:
            team, players = squad
            st = _tm_stats_load()
            fixed = []
            for pos, nick in players:      # ник с опечаткой привязываем к уже известному игроку
                key = await tm_resolve_key(st, nick)
                fixed.append([pos, st["players"][key].get("name") or nick if key else nick])
            async with TM_LOCK:
                tm_save_squad(team, fixed)
            return
        mkey = f"{chat_id}:{msg_id}"
        note = text or "📷 скриншот"
        async with TM_LOCK:
            st = _tm_stats_load()
            now = time.time()
            existing = next((r for r in st["matches"].values() if mkey in r["msgs"]), None)
            if existing:   # правка сообщения матча — пересчитать весь матч заново
                existing["msgs"][mkey] = note
                obj = await tm_ai(tm_prompt(st, _tm_log(existing), None))
                if obj and _tm_conf(obj) >= TM_AI_MIN_CONF:
                    _tm_apply(st, existing, obj)
                    if existing.get("final"):
                        await tm_report(bot, existing, link)
                atomic_dump(tm_stats_file(), st)
                return
            if not image and not TM_HINT_RE.search(text):
                return
            recent = [r for r in st["matches"].values() if now - r.get("t", 0) < TM_WINDOW]
            cand = max((r for r in recent if r.get("chat") == chat_id), key=lambda r: r["t"], default=None)
            obj = await tm_ai(tm_prompt(st, _tm_log(cand) if cand else [], text or None), image)
            if not obj or not obj.get("about_match") or _tm_conf(obj) < TM_AI_MIN_CONF:
                if obj is None:
                    note = "ИИ не ответил (ключ, модель или сеть): результат не записан"
                elif not obj.get("about_match"):
                    note = f"ИИ не увидел матч в сообщении (уверенность {_tm_conf(obj):.2f})"
                else:
                    note = f"ИИ не уверен ({_tm_conf(obj):.2f} < {TM_AI_MIN_CONF}): результат не записан"
                try:
                    await bot.send_message(CONFIGS[bot.id]["admin_chat"],
                                           f"⚠️ {note}\nТекст: {(text or '(скриншот)')[:300]}\n"
                                           f"Сборка: {BUILD_VERSION}")
                except Exception:
                    logging.warning("не удалось сообщить о неуверенности ИИ")
                return
            target = cand if (cand and obj.get("same")) else None
            a, b = tm_find_team(st, obj.get("team_a")), tm_find_team(st, obj.get("team_b"))
            if target is None and a and b:
                # тот же матч уже пишут в другом чате (канал + группа) — один матч, пересчёт по всем сообщениям
                target = max((r for r in recent if {r.get("a"), r.get("b")} == {a, b}), key=lambda r: r["t"], default=None)
                if target is not None:
                    target["msgs"][mkey] = note
                    target["t"] = now
                    obj = await tm_ai(tm_prompt(st, _tm_log(target), None))
                    if not obj or _tm_conf(obj) < TM_AI_MIN_CONF:
                        atomic_dump(tm_stats_file(), st)
                        return
            if target is None:
                st["seq"] = st.get("seq", 0) + 1
                target = {"n": st["seq"], "chat": chat_id, "msgs": {}, "t": now}
                st["matches"][mkey] = target
            target["msgs"][mkey] = note
            target["t"] = now
            _tm_apply(st, target, obj)
            if target.get("final"):
                await tm_report(bot, target, link)
            atomic_dump(tm_stats_file(), st)
    except Exception:
        logging.exception("Статистика: не удалось обработать сообщение %s:%s", chat_id, msg_id)


def _tm_group_ok(bot: Bot, m: Message) -> bool:
    cfg = CONFIGS.get(bot.id, {})
    return (bool(cfg.get("player_stats")) and m.chat.type in ("group", "supergroup")
            and m.chat.id != cfg.get("admin_chat") and not (m.from_user and m.from_user.is_bot)
            and (bool(m.photo) or not (m.text or "").startswith("/")))


async def _tm_photo_b64(bot: Bot, m: Message) -> str:
    """Скриншот из сообщения -> base64 JPEG: ИИ читает счёт и голы с картинки."""
    if not m.photo:
        return ""
    import base64
    try:
        f = await bot.get_file(m.photo[-1].file_id)
        buf = await bot.download_file(f.file_path)
        return base64.b64encode(buf.read()).decode()
    except Exception:
        logging.warning("Статистика: не удалось скачать фото", exc_info=True)
        return ""


TM_QUEUE = None       # сообщения лиги разбираем строго по очереди: состав раньше результата
TM_WORKER = None


async def _tm_worker():
    """Один обработчик на все сообщения: посты в канале и группе идут в том порядке, в каком пришли."""
    while True:
        bot, chat_id, msg_id, text, link, m = await TM_QUEUE.get()
        try:
            image = await _tm_photo_b64(bot, m)
            await tm_on_text(bot, chat_id, msg_id, text, link, image)
        except Exception:
            logging.exception("Статистика: ошибка обработки сообщения %s:%s", chat_id, msg_id)
        finally:
            TM_QUEUE.task_done()


def _tm_spawn(bot: Bot, m: Message):
    """Ставит сообщение лиги в очередь; скриншот скачивается уже в обработчике."""
    global TM_QUEUE, TM_WORKER
    try:
        link = m.get_url() or ""
    except Exception:
        link = ""
    if TM_QUEUE is None:
        TM_QUEUE = asyncio.Queue()
    TM_QUEUE.put_nowait((bot, m.chat.id, m.message_id, m.text or m.caption or "", link, m))
    if TM_WORKER is None or TM_WORKER.done():
        TM_WORKER = asyncio.create_task(_tm_worker())


class TmStatsMiddleware(BaseMiddleware):
    """Видит все сообщения групп лиги (раньше остальных обработчиков) и считает статистику в фоне."""
    async def __call__(self, handler, event, data):
        try:
            bot = data.get("bot")
            if bot is not None and isinstance(event, Message) and _tm_group_ok(bot, event):
                _tm_spawn(bot, event)
        except Exception:
            logging.exception("Статистика: ошибка в middleware")
        return await handler(event, data)


dp.message.outer_middleware(TmStatsMiddleware())


class TmStatsBotMiddleware(BaseMiddleware):
    """Запоминает id бота в контексте: у бота с "player_stats_file" свой файл статистики игроков."""
    async def __call__(self, handler, event, data):
        bot = data.get("bot")
        token = TM_STATS_BOT.set(bot.id if bot is not None else None)
        try:
            return await handler(event, data)
        finally:
            TM_STATS_BOT.reset(token)


dp.message.outer_middleware(TmStatsBotMiddleware())
dp.callback_query.outer_middleware(TmStatsBotMiddleware())
dp.channel_post.outer_middleware(TmStatsBotMiddleware())
dp.edited_message.outer_middleware(TmStatsBotMiddleware())
dp.edited_channel_post.outer_middleware(TmStatsBotMiddleware())


@dp.channel_post()
async def tm_channel_post(m: Message, bot: Bot):
    """Посты каналов, где бот админ: составы и результаты матчей (текст, подпись или скриншот)."""
    if CONFIGS.get(bot.id, {}).get("player_stats"):
        _tm_spawn(bot, m)


@dp.edited_channel_post()
async def tm_channel_edit(m: Message, bot: Bot):
    if CONFIGS.get(bot.id, {}).get("player_stats"):
        _tm_spawn(bot, m)


@dp.edited_message(F.chat.type.in_({"group", "supergroup"}))
async def tm_group_edit(m: Message, bot: Bot):
    if _tm_group_ok(bot, m):
        _tm_spawn(bot, m)


@dp.message(Command("matches"), F.chat.type == "private")
async def tm_matches_cmd(message: Message, bot: Bot):
    if not CONFIGS[bot.id].get("player_stats") or not is_bot_owner(bot, message.from_user.id):
        return
    st = _tm_stats_load()
    recs = sorted(st["matches"].values(), key=lambda r: r.get("t", 0), reverse=True)[:15]
    if not recs:
        return await message.answer("Матчей пока нет. Добавьте бота админом в канал и группу лиги.")
    lines = []
    for r in recs:
        res = r.get("res") or {}
        score = f"{res.get('sa')}:{res.get('sb')}" if res.get("sa") is not None and res.get("sb") is not None else "—"
        mark = "📥" if r.get("in_base") else ("✅" if res.get("ok") else "⚠️")
        tail = "" if res.get("ok") else " — " + "; ".join(res.get("errors") or ["не понял"])
        lines.append(f"{mark} №{r.get('n')} {r.get('an', '?')} {score} {r.get('bn', '?')}{tail}")
    await message.answer("Последние матчи (✅ в статистике, ⚠️ не записан, 📥 уже в импортированной базе):\n\n"
                         + "\n".join(lines) + "\n\n/delmatch № — убрать матч из статистики")


@dp.message(Command("delmatch"), F.chat.type == "private")
async def tm_delmatch_cmd(message: Message, command: CommandObject, bot: Bot):
    if not CONFIGS[bot.id].get("player_stats") or not is_bot_owner(bot, message.from_user.id):
        return
    arg = (command.args or "").strip().lstrip("№#")
    async with TM_LOCK:
        st = _tm_stats_load()
        key = next((k for k, r in st["matches"].items() if str(r.get("n")) == arg), None)
        if not key:
            return await message.answer("Нет такого матча. Список: /matches")
        st["matches"].pop(key)
        atomic_dump(tm_stats_file(), st)
    await message.answer(f"🗑 Матч №{arg} убран из статистики.")


def tm_stats_page(sort: str = "goals", page: int = 0) -> tuple:
    """Таблица игроков: база (/playersimport) + проверенные матчи; страница по 15 строк."""
    st = _tm_stats_load()
    rows = sorted(tm_totals(st).values(), key=lambda r: (-r["goals"], -r["assists"], -r["saves"], r["name"].lower()))
    if not rows:
        return ("📊 Статистика игроков пока пуста.\n\n"
                "Порядок: 1) добавьте бота админом в канал лиги и пришлите пост «состав Команда» + строки «Гк Ник»; "
                "2) пишите результаты и голы в канал или группу лиги. "
                "Или загрузите базу командой /playersimport."), None
    per = 15
    pages = max(1, (len(rows) + per - 1) // per)
    page = min(max(page, 0), pages - 1)
    chunk = rows[page * per:(page + 1) * per]
    head = f"{'#':>2} {'ИГРОК':<13} {'ПОЗ':<4} {'Г':>3} {'А':>3} {'СЕЙВ':>4} {'М':>3}"
    body = [f"{page * per + i:>2} {html.escape(r['name'][:13]):<13} {html.escape(str(r['pos'])[:4]):<4} "
            f"{r['goals']:>3} {r['assists']:>3} {r['saves']:>4} {r['matches']:>3}"
            for i, r in enumerate(chunk, 1)]
    text = (f"📊 Статистика игроков · по {TM_SORTS.get(sort, 'голам')} · стр. {page + 1}/{pages}\n\n"
            + "<pre>" + "\n".join([head] + body) + "</pre>")
    nav = [InlineKeyboardButton(text="⬅️", callback_data=f"tmp:{sort}:{page - 1}")] if page > 0 else []
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"tmp:{sort}:{page + 1}"))
    sorts = [InlineKeyboardButton(text=t, callback_data=f"tmp:{k}:0") for k, t in TM_SORTS.items()]
    return text, InlineKeyboardMarkup(inline_keyboard=[sorts] + ([nav] if nav else []))


TM_IMPORT_HINT = (
    "Пришлите таблицу так — командой и строками ниже:\n\n"
    "/playersimport\n"
    "ИГРОК ПОЗИЦИЯ ГОЛЫ АССИСТЫ СЕЙВЫ МАТЧИ\n"
    "Excellent ST 8 5 0 3\n"
    "Санс CAM 6 0 0 2\n\n"
    "Можно скопировать вашу таблицу целиком, с номерами, заголовком и табуляцией:"
    " бот пропустит заголовок и номер. Или ответьте этой командой на сообщение с таблицей."
)


TM_IMPORT_WAIT = {}   # (id бота, id пользователя) -> время: ждём таблицу следующим сообщением


@dp.message(Command("playersimport"), F.chat.type == "private")
async def tm_players_import(message: Message, command: CommandObject, bot: Bot):
    """База статистики: строки «ИГРОК ПОЗИЦИЯ ГОЛЫ АССИСТЫ СЕЙВЫ МАТЧИ» — в ответе, после команды или следующим сообщением."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    text = command.args or (message.reply_to_message.text if message.reply_to_message else "") or ""
    if not text.strip():
        TM_IMPORT_WAIT[(bot.id, message.from_user.id)] = time.monotonic()
        return await message.answer(TM_IMPORT_HINT + "\n\nМожно и так: отправьте /playersimport, а следующим сообщением — таблицу.")
    await tm_do_import(message, bot, text)


async def tm_do_import(message: Message, bot: Bot, text: str):
    """Загрузка базы под замком: не спорит с разбором матчей."""
    async with TM_LOCK:
        await tm_import_body(message, bot, text)


async def tm_import_body(message: Message, bot: Bot, text: str):
    """Разбор таблицы базы: цифры заменяют базу, матчи прибавляются к ней."""
    st = _tm_stats_load()
    added, skipped, seen, rows = 0, [], set(), {}
    for n, ln in enumerate(text.splitlines(), 1):
        parts = tm_fix_mojibake(ln).replace("\t", " ").split()
        while parts and (parts[0].isdigit() or parts[0] in ("#", "№")):
            parts = parts[1:]      # номер строки и решётка из таблицы
        if not parts:
            continue
        if not (len(parts) >= 6 and all(x.isdigit() for x in parts[-4:])):
            if not any(x.upper() in ("ИГРОК", "PLAYER", "ПОЗИЦИЯ", "POSITION") for x in parts):
                skipped.append(str(n))   # заголовок таблицы пропускаем молча
            continue
        nick, pos = tm_fix_mojibake(" ".join(parts[:-5]).strip()), tm_fix_mojibake(parts[-5])
        if not nick:
            skipped.append(str(n))
            continue
        if tm_is_username(nick):        # юзернеймы (@имя, имя_0) в базу не заносим
            continue
        g, a, sv, mt = (int(x) for x in parts[-4:])
        key = await tm_resolve_key(st, nick)          # ник с опечаткой — к тому же игроку
        if key:
            row = st["players"][key]
            nick = row.get("name") or nick
            if key in seen:                            # тот же игрок дважды в одной таблице — складываем
                row["goals"] += g
                row["assists"] += a
                row["saves"] += sv
                row["matches"] += mt
                continue
        else:
            row = _tm_row(nick, pos)
            key = nick.lower()
        seen.add(key)
        row.update({"name": nick, "pos": pos, "goals": g, "assists": a, "saves": sv, "matches": mt})
        rows[key] = row
        added += 1
    # Таблица — это вся база: старые записи, которых в ней нет, уходят (матчи прибавятся из своей базы).
    st["players"] = rows
    atomic_dump(tm_stats_file(), st)
    answer = f"✅ Загружено игроков: {added}. Таблица: /players."
    if skipped:
        answer += "\n⚠️ Не разобраны строки: " + ", ".join(skipped) + " (нужны позиция и четыре числа)."
    await message.answer(answer)


@dp.message(F.chat.type == "private", ~F.text.startswith("/"))
async def tm_import_next(message: Message, bot: Bot):
    """Таблица базы: следующим сообщением после /playersimport или просто присланная владельцем."""
    if not is_bot_owner(bot, message.from_user.id):
        raise SkipHandler()
    key = (bot.id, message.from_user.id)
    when = TM_IMPORT_WAIT.get(key)
    rows = tm_table_lines(message.text)
    if rows:
        TM_IMPORT_WAIT.pop(key, None)
        return await tm_do_import(message, bot, message.text or "")
    if when and time.monotonic() - when <= 300:
        raise SkipHandler()      # ждём таблицу дальше: это не она
    raise SkipHandler()


def tm_table_lines(text: str) -> int:
    """Сколько строк похожи на таблицу игроков: позиция и четыре числа."""
    count = 0
    for ln in (text or "").splitlines():
        parts = tm_fix_mojibake(ln).replace("\t", " ").split()
        while parts and (parts[0].isdigit() or parts[0] in ("#", "№")):
            parts = parts[1:]
        if len(parts) >= 6 and all(x.isdigit() for x in parts[-4:]):
            count += 1
    return count


def tm_player_key(st: dict, nick: str):
    """Ключ игрока по нику: точный, иначе единственный похожий (кириллица = латиница)."""
    n = str(nick or "").strip().lstrip("@").lower()
    if n in st["players"]:
        return n
    return tm_lookup_key(st, nick)


@dp.message(Command("mergeplayers"), F.chat.type == "private")
async def tm_merge_players(message: Message, command: CommandObject, bot: Bot):
    """Слить дубль: /mergeplayers Старый = Новый (цифры старого прибавляются к новому)."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    arg = (command.args or "").strip()
    sep = "=" if "=" in arg else (">" if ">" in arg else "")
    if not sep:
        return await message.answer("Формат: /mergeplayers Старый = Новый\n"
                                    "Цифры старого прибавятся к новому, старая запись удалится.")
    old, new = (x.strip() for x in arg.split(sep, 1))
    st = _tm_stats_load()
    ok, nk = tm_player_key(st, old), tm_player_key(st, new)
    if not ok or not nk or ok == nk:
        return await message.answer("Не нашёл оба ника в /players. Проверьте написание.")
    src, dst = st["players"][ok], st["players"][nk]
    for field in ("goals", "assists", "saves", "matches"):
        dst[field] = dst.get(field, 0) + src.get(field, 0)
    st["players"].pop(ok, None)
    for sq in st["squads"].values():
        for p in sq.get("players", []):
            if tm_norm_nick(p[1]) == tm_norm_nick(src.get("name") or ok):
                p[1] = dst.get("name") or new
    atomic_dump(tm_stats_file(), st)
    await message.answer(f"✅ {src.get('name')} → {dst.get('name')}: голы {dst['goals']}, ассисты {dst['assists']}, "
                         f"сейвы {dst['saves']}, матчи {dst['matches']}.")


@dp.message(Command("delplayer"), F.chat.type == "private")
async def tm_del_player(message: Message, command: CommandObject, bot: Bot):
    """Удалить игрока из статистики: /delplayer Ник (например, лишний дубль)."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    st = _tm_stats_load()
    key = tm_player_key(st, command.args or "")
    if not key:
        return await message.answer("Не нашёл такого игрока в /players.")
    row = st["players"].pop(key)
    for sq in st["squads"].values():
        sq["players"] = [p for p in sq.get("players", []) if tm_norm_nick(p[1]) != tm_norm_nick(row.get("name") or key)]
    atomic_dump(tm_stats_file(), st)
    await message.answer(f"🗑 {row.get('name')} удалён из статистики. Таблица: /players.")


@dp.message(Command("delteam"), F.chat.type == "private")
async def tm_del_team(message: Message, command: CommandObject, bot: Bot):
    """Удалить состав команды: /delteam Название (статистика игроков и матчи остаются)."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    st = _tm_stats_load()
    key = tm_find_team(st, command.args or "")
    if not key:
        return await message.answer("Не нашёл такой состав. Список: /players (составы приходят постом в канал).")
    name = st["squads"].pop(key).get("name") or command.args
    atomic_dump(tm_stats_file(), st)
    await message.answer(f"🗑 Состав «{name}» удалён. Статистика игроков и матчи остались.")


@dp.message(Command("resetstats"), F.chat.type == "private")
async def tm_reset_stats(message: Message, command: CommandObject, bot: Bot):
    """Стереть всю статистику игроков: /resetstats да (составы, игроки и матчи)."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    if (command.args or "").strip().lower() != "да":
        return await message.answer(
            "⚠️ Это удалит ВСЮ статистику игроков: составы, игроков и матчи.\n"
            "Чтобы точно стереть, отправьте: /resetstats да\n"
            "Базу потом можно снова загрузить через /playersimport."
        )
    atomic_dump(tm_stats_file(), {"squads": {}, "players": {}, "matches": {}, "seq": 0})
    await message.answer("🧹 Статистика игроков стёрта полностью: составов, игроков и матчей больше нет. "
                          "Заново: состав постом в канал и /playersimport для базы.")


@dp.message(Command("statsdebug"), F.chat.type == "private")
async def tm_stats_debug(message: Message, bot: Bot):
    """Почему статистика не считается: /statsdebug — что реально лежит в базе и что было с матчами."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    st = _tm_stats_load()
    squads = st["squads"]
    matches = st["matches"]
    lines = [
        f"Сборка: {BUILD_VERSION}",
        f"Флаг player_stats: {'вкл' if CONFIGS[bot.id].get('player_stats') else 'ВЫКЛ'}",
        f"Составов: {len(squads)} · игроков в базе: {len(st['players'])} · матчей: {len(matches)}",
        f"ИИ: {'есть ключ' if TM_AI_KEY else 'НЕТ КЛЮЧА'} · модель {TM_AI_MODEL} · порог {TM_AI_MIN_CONF}",
        "Составы: " + (", ".join(v.get("name") or k for k, v in list(squads.items())[:10]) or "нет"),
    ]
    for rec in sorted(matches.values(), key=lambda r: r.get("t", 0), reverse=True)[:5]:
        res = rec.get("res") or {}
        score = f"{res.get('sa')}:{res.get('sb')}" if res.get("sa") is not None else "—"
        lines.append(f"№{rec.get('n')} {rec.get('an', '?')} {score} {rec.get('bn', '?')}: "
                     + ("записан" if res.get("ok") else "; ".join(res.get("errors") or ["не понял"])))
        for mtext in list(rec.get("msgs", {}).values())[-1:]:
            lines.append("  текст: " + (mtext or "")[:160].replace("\n", " / "))
    await message.answer("\n".join(lines))


@dp.message(Command("players"), F.chat.type == "private")
async def tm_players_table(message: Message, bot: Bot):
    text, kb = tm_stats_page()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@dp.callback_query(F.data == "menu_players_stats")
async def tm_menu_players(call: CallbackQuery, bot: Bot):
    text, kb = tm_stats_page()
    await call.answer()
    await safe_edit(call.message, text, parse_mode="HTML", reply_markup=kb)


@dp.callback_query(F.data.startswith("tmp:"))
async def tm_players_page(call: CallbackQuery, bot: Bot):
    _, sort, page = call.data.split(":")
    text, kb = tm_stats_page(sort, int(page))
    await call.answer()
    await safe_edit(call.message, text, parse_mode="HTML", reply_markup=kb)


@dp.message(F.chat.type.in_({"group", "supergroup"}), F.text, is_stats_chat)
async def admin_message_stats(message: Message, bot: Bot):
    cfg = CONFIGS[bot.id]

    # Любой участник группы может запросить статистику.
    if asks_for_stats(message.text):
        stats = ADMIN_MESSAGE_STATS.setdefault(str(bot.id), {})
        warn_records = WARNS.get(str(bot.id), {})
        names = await get_admin_rows(bot, cfg, stats, warn_records)
        for admin_uid, admin_name in names.items():
            item = stats.setdefault(admin_uid, {"name": admin_name, "count": 0})
            item["name"] = admin_name
        lines = sorted(stats.values(), key=lambda x: (-x.get("count", 0), x.get("name", "").lower()))
        response = "📊 Статистика сообщений участников группы:\n\n" + "\n".join(
            f"• {item['name']} — {item.get('count', 0)} сообщ." for item in lines
        )
        fetch_error = ADMIN_FETCH_ERRORS.get(str(bot.id))
        if fetch_error:
            response += "\n\n⚠️ Не удалось получить администраторов группы. Ошибка: " + fetch_error[:250]
        return await message.reply(response)

    # Считаем сообщения всех участников группы.
    uid = str(message.from_user.id)
    rec = ADMIN_MESSAGE_STATS.setdefault(str(bot.id), {}).setdefault(
        uid, {"name": message.from_user.full_name, "count": 0}
    )
    rec["name"] = message.from_user.full_name
    rec["count"] = rec.get("count", 0) + 1
    save_admin_message_stats()
    # Не перехватываем обычные команды и другие групповые обработчики.
    # Без SkipHandler этот обработчик статистики поглощал /admin и бот молчал.
    raise SkipHandler()



INFO_EDIT_LABELS = {"tmm": "👥 Состав TMM", "admins": "🛡 Наши админы", "mirror": "🪞 Зеркало"}


def editable_info(bot_id) -> list:
    return CONFIGS.get(bot_id, {}).get("editable_info") or ["admins"]


def _info_edit_rows():
    return [[InlineKeyboardButton(text=INFO_EDIT_LABELS[k], callback_data=f"panel_edit:{k}")]
            for k in editable_info(CURRENT_BOT_ID.get())]


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    kb = _admin_panel_rows()
    hide = set(CONFIGS.get(CURRENT_BOT_ID.get(), {}).get("hide_panel", ()))
    if hide:
        kb = [[b for b in row if b.callback_data not in hide] for row in kb]
        kb = [row for row in kb if row]
    return InlineKeyboardMarkup(inline_keyboard=kb)


def _admin_panel_rows() -> list:
    return [
        [InlineKeyboardButton(text="📊 Статистика админов", callback_data="panel_week"),
         InlineKeyboardButton(text="📅 За день", callback_data="panel_day"),
         InlineKeyboardButton(text="🏅 За всё время", callback_data="panel_total_stats")],
        [InlineKeyboardButton(text="🔒 Закрыть приём", callback_data="panel_close"), InlineKeyboardButton(text="🔓 Открыть приём", callback_data="panel_open")],
        [InlineKeyboardButton(text="✍️ Написать от лица бота", callback_data="panel_write")],
        *_info_edit_rows(),
        [InlineKeyboardButton(text="🖼 Установить баннер", callback_data="panel_banner")],
        [InlineKeyboardButton(text="🚫 Бан", callback_data="panel_ban"), InlineKeyboardButton(text="⚠️ Варн", callback_data="panel_warn")],
        [InlineKeyboardButton(text="📋 Бан СНГ (заявка)", callback_data="panel_sng")],
        [InlineKeyboardButton(text="📢 Спонсоры (подписки)", callback_data="panel_sponsors")],
    ]


@dp.callback_query(F.data == "switch_mode")
async def switch_mode(call: CallbackQuery, bot: Bot):
    """Каждый пользователь сам выбирает режим: клубный футбол или чемпионат мира."""
    modes = CONFIGS[bot.id].get("modes")
    if not modes:
        return await call.answer()
    keys = list(modes)
    new = keys[(keys.index(bot_mode(bot.id, call.from_user.id)) + 1) % len(keys)]
    book = MODES.get(str(bot.id))
    if not isinstance(book, dict):
        book = MODES[str(bot.id)] = {}
    book[str(call.from_user.id)] = new
    try:
        atomic_dump(MODES_FILE, MODES)
    except Exception:
        logging.exception("Не удалось сохранить режим")
    CURRENT_USER_ID.set(call.from_user.id)
    await call.answer(f"Режим: {modes[new].get('label', new)}")
    await safe_edit(call.message, start_text_of(bot.id), reply_markup=main_menu(bot.id))

@dp.message(F.chat.type.in_({"group", "supergroup"}), Command("admin"))
async def group_admin_panel(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        logging.warning("/admin denied: bot_id=%s user_id=%s config=%s", bot.id, message.from_user.id, CONFIGS.get(bot.id, {}).get("name"))
        return await message.answer("⛔ Нет доступа.")
    await state.clear()
    await message.answer("⚙️ Админ-панель", reply_markup=admin_panel_keyboard())


@dp.message(F.chat.type == "private", Command("admin"))
async def private_admin_panel(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        logging.warning("/admin private denied: bot_id=%s user_id=%s config=%s", bot.id, message.from_user.id, CONFIGS.get(bot.id, {}).get("name"))
        return await message.answer("⛔ Нет доступа.")
    await state.clear()
    await message.answer("⚙️ Админ-панель", reply_markup=admin_panel_keyboard())


@dp.callback_query(F.data == "menu_admin")
async def menu_admin_button(call: CallbackQuery, state: FSMContext, bot: Bot):
    """Кнопка «🛠 Админ-панель» в меню бота HLTV ACL (то же, что /admin)."""
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("⛔ Нет доступа", show_alert=True)
    await state.clear()
    await call.answer()
    await call.message.answer("⚙️ Админ-панель", reply_markup=admin_panel_keyboard())


def sponsor_admin_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить канал", callback_data="sponsor_add")],
        [InlineKeyboardButton(text="➖ Удалить канал", callback_data="sponsor_remove")],
        [InlineKeyboardButton(text="⬅️ В админ-панель", callback_data="sponsor_back")],
    ])


def sponsor_admin_text(bot_id: int) -> str:
    entries = sponsor_entries(bot_id)
    if not entries:
        return "📢 Каналы-спонсоры не добавлены.\n\nДобавьте публичный канал, где вы и бот являетесь администраторами."
    lines = ["📢 Каналы-спонсоры:"]
    for entry in entries:
        channel = entry.get("username") or entry.get("chat")
        lines.append(f"• {entry.get('title') or 'Канал'} — {channel}")
    return "\n".join(lines)


@dp.callback_query(F.data == "panel_sponsors")
async def panel_sponsors(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.clear()
    await call.answer()
    await call.message.answer(sponsor_admin_text(bot.id), reply_markup=sponsor_admin_keyboard())


@dp.callback_query(F.data == "sponsor_back")
async def panel_sponsors_back(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.clear()
    await call.answer()
    await call.message.answer("⚙️ Админ-панель", reply_markup=admin_panel_keyboard())


async def can_unpublish(bot: Bot, uid: int, chat_id: int) -> bool:
    """Удалять опубликованные заявки может любой админ бота или админ группы админов."""
    if panel_allowed(bot.id, uid):
        return True
    try:
        member = await bot.get_chat_member(chat_id, uid)
        return member.status in ("administrator", "creator")
    except Exception:
        return False


@dp.callback_query(F.data.startswith("unpub:"))
async def unpublish(call: CallbackQuery, bot: Bot):
    """Отмена публикации: удаляет из канала заявку целиком (фото/видео и текст), доступно всем админам."""
    _, bot_id, msg_id = call.data.split(":")
    key = (int(bot_id), call.message.chat.id, int(msg_id))
    info = PUBLISHED.get(key)
    if not info:
        return await call.answer("Публикация уже отменена или не найдена.", show_alert=True)
    if not await can_unpublish(bot, call.from_user.id, call.message.chat.id):
        return await call.answer("Удалять публикации могут только админы.", show_alert=True)
    deleted = 0
    for mid in info["ids"]:
        try:
            await bot.delete_message(info["chat"], mid)
            deleted += 1
        except Exception:
            logging.exception("Не удалось удалить пост %s из канала", mid)
    PUBLISHED.pop(key, None)
    who = call.from_user.full_name + (f" (@{call.from_user.username})" if call.from_user.username else "")
    when = datetime.now(MSK).strftime("%d.%m.%Y %H:%M")
    await call.answer()
    await safe_edit(call.message, f"↩️ Публикация удалена.\n🗑 Удалил: {who}\n🕐 {when}\nУдалено сообщений из канала: {deleted}.")
    try:
        await bot.send_message(
            CONFIGS[bot.id]["admin_chat"],
            f"🗑 Заявка удалена из {info['chat']}\nКто: {who}, ID {call.from_user.id}\nКогда: {when}",
        )
    except Exception:
        logging.exception("Не удалось записать удаление заявки в группу админов")


@dp.callback_query(F.data == "panel_total_stats")
async def panel_total_stats(call: CallbackQuery, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await call.answer()
    rows = TOTAL_STATS.get(str(bot.id), {})
    if not rows:
        return await call.message.answer("📊 Статистика за всё время пока пуста.")
    ranked = sorted(rows.values(), key=lambda r: r.get("acc", 0) + r.get("rej", 0), reverse=True)
    lines = [f"{i}. {r['name']} — {r.get('acc', 0)}✅ | {r.get('rej', 0)}❌" for i, r in enumerate(ranked, 1)]
    await call.message.answer("📊 Статистика за всё время\n\n" + "\n".join(lines))


@dp.callback_query(F.data == "sponsor_add")
async def panel_sponsor_add_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.set_state(AdminPanel.sponsor_add)
    await call.answer()
    await call.message.answer(
        "Отправьте @username или ссылку t.me канала.\n"
        "Для подтверждения бот проверит, что вы администратор этого канала "
        "и что бот тоже назначен администратором.\n\n"
        "Для отмены отправьте /cancel."
    )


@dp.message(AdminPanel.sponsor_add, F.text)
async def panel_sponsor_add(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    raw = (message.text or "").strip()
    if raw.lower() in ("/cancel", "cancel"):
        await state.clear()
        return await message.answer("✅ Отменено.", reply_markup=sponsor_admin_keyboard())
    match = re.fullmatch(r"(?:https?://)?t\.me/([A-Za-z0-9_]{5,})/?", raw, flags=re.IGNORECASE)
    if match:
        chat_ref = "@" + match.group(1)
    elif re.fullmatch(r"@[A-Za-z0-9_]{5,}", raw):
        chat_ref = raw
    elif re.fullmatch(r"-?\d+", raw):
        chat_ref = int(raw)
    else:
        return await message.answer("Укажите публичный канал: @username или ссылку https://t.me/username.")

    try:
        chat = await bot.get_chat(chat_ref)
    except Exception as error:
        return await message.answer(f"Не удалось найти канал. Проверьте ссылку и доступ бота: {str(error)[:250]}")
    if chat.type != "channel":
        return await message.answer("Указанный чат не является каналом. Пришлите канал, а не группу или супергруппу.")
    if not chat.username:
        return await message.answer("Для добавления у канала должен быть публичный @username.")

    try:
        requester = await bot.get_chat_member(chat.id, message.from_user.id)
    except Exception as error:
        return await message.answer(
            "Не удалось проверить ваши права. Убедитесь, что бот добавлен администратором канала. "
            f"Ошибка: {str(error)[:180]}"
        )
    if requester.status not in ("administrator", "creator"):
        return await message.answer("⛔ Добавить спонсора может только администратор или владелец этого канала.")

    try:
        bot_member = await bot.get_chat_member(chat.id, bot.id)
    except Exception as error:
        return await message.answer(
            "Не удалось проверить права бота в канале. Назначьте бота администратором и повторите. "
            f"Ошибка: {str(error)[:180]}"
        )
    if bot_member.status not in ("administrator", "creator"):
        return await message.answer("⛔ Сначала назначьте этого бота администратором канала.")

    bot_key = str(bot.id)
    entries = SPONSORS.get(bot_key)
    if not isinstance(entries, list):
        entries = SPONSORS[bot_key] = []
    if any(str(entry.get("chat")) == str(chat.id) for entry in sponsor_entries(bot.id)):
        await state.clear()
        return await message.answer("Этот канал уже добавлен.", reply_markup=sponsor_admin_keyboard())
    entry = {
        "title": chat.title or f"@{chat.username}",
        "username": f"@{chat.username}",
        "chat": chat.id,
        "url": f"https://t.me/{chat.username}",
    }
    entries.append(entry)
    try:
        atomic_dump(SPONSORS_FILE, SPONSORS)
    except Exception:
        entries.pop()
        logging.exception("Не удалось сохранить список каналов-спонсоров")
        return await message.answer("❌ Не удалось сохранить список спонсоров. Проверьте доступ к /data.")
    await state.clear()
    await message.answer(f"✅ Добавлен канал {entry['username']}.", reply_markup=sponsor_admin_keyboard())


@dp.callback_query(F.data == "sponsor_remove")
async def panel_sponsor_remove_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    entries = sponsor_entries(bot.id)
    if not entries:
        return await call.answer("Список спонсоров пуст", show_alert=True)
    await state.set_state(AdminPanel.sponsor_remove)
    await call.answer()
    await call.message.answer(
        sponsor_admin_text(bot.id) + "\n\nОтправьте @username или Telegram ID канала для удаления.\n"
        "Для отмены отправьте /cancel."
    )


@dp.message(AdminPanel.sponsor_remove, F.text)
async def panel_sponsor_remove(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    raw = (message.text or "").strip()
    if raw.lower() in ("/cancel", "cancel"):
        await state.clear()
        return await message.answer("✅ Отменено.", reply_markup=sponsor_admin_keyboard())
    match = re.fullmatch(r"(?:https?://)?t\.me/([A-Za-z0-9_]{5,})/?", raw, flags=re.IGNORECASE)
    key = ("@" + match.group(1) if match else raw).lower()
    entries = sponsor_entries(bot.id)
    found = None
    for entry in entries:
        candidates = {
            str(entry.get("chat", "")).lower(),
            str(entry.get("username", "")).lower(),
            str(entry.get("title", "")).lower(),
        }
        if key in candidates or key.lstrip("@") in {c.lstrip("@") for c in candidates}:
            found = entry
            break
    if found is None:
        return await message.answer("Канал не найден. Пришлите его @username или ID, указанный в списке.")
    bot_key = str(bot.id)
    original = SPONSORS.get(bot_key, [])
    if not isinstance(original, list):
        original = []
    SPONSORS[bot_key] = [entry for entry in original if not isinstance(entry, dict) or str(entry.get("chat")) != str(found.get("chat"))]
    try:
        atomic_dump(SPONSORS_FILE, SPONSORS)
    except Exception:
        SPONSORS[bot_key] = original
        logging.exception("Не удалось сохранить список каналов-спонсоров")
        return await message.answer("❌ Не удалось сохранить изменения. Проверьте доступ к /data.")
    await state.clear()
    await message.answer("✅ Канал удалён из списка спонсоров.", reply_markup=sponsor_admin_keyboard())


@dp.message(Command("cancel"))
async def cancel_admin_fsm(message: Message, state: FSMContext, bot: Bot):
    if await state.get_state() is None:
        return
    await state.clear()
    kb = sponsor_admin_keyboard() if message.chat.type == "private" else None
    await message.answer("✅ Отменено.", reply_markup=kb)


# ---------- Модерация и заявки «Бан СНГ» (боты с new_features) ----------
def moderation_panel_ok(bot_id: int, user_id: int) -> bool:
    return bot_id in CONFIGS and panel_allowed(bot_id, user_id)


def sng_preview_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📨 Опубликовать", callback_data="sng_publish")],
        [InlineKeyboardButton(text="✏️ Исправить", callback_data="sng_edit"), InlineKeyboardButton(text="❌ Отменить", callback_data="sng_cancel")],
    ])


async def resolve_user_id(bot: Bot, text: str):
    """Telegram ID из текста: число (5+ цифр) или @юзернейм (если Telegram даёт боту его найти). Иначе None."""
    text = (text or "").strip()
    m = re.search(r"\d{5,}", text)
    if m:
        return m.group(0)
    if re.fullmatch(r"@\w{3,}", text):
        found = await lookup_username(bot, text)
        if found:
            return str(found[0])
        try:
            return str((await bot.get_chat(text)).id)
        except Exception:
            return None
    return None


@dp.callback_query(F.data.in_({"panel_ban", "panel_warn", "panel_sng"}))
async def panel_moderation_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.clear()
    if call.data == "panel_ban":
        await state.set_state(AdminPanel.ban_target)
        prompt = "🚫 Введите Telegram ID (или @юзернейм) пользователя для бана:"
    elif call.data == "panel_warn":
        await state.set_state(AdminPanel.warn_target)
        prompt = "⚠️ Введите Telegram ID (или @юзернейм) пользователя для варна:"
    else:
        await state.set_state(AdminPanel.sng_target)
        prompt = "📋 Бан СНГ\nВведите юзернейм или Telegram ID нарушителя:"
    await call.answer()
    await call.message.answer(prompt)


@dp.message(AdminPanel.ban_target)
async def panel_ban_target(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    uid = await resolve_user_id(bot, message.text)
    if not uid:
        return await message.answer("Не нашёл пользователя. Пришлите числовой Telegram ID (минимум 5 цифр) или @юзернейм (бот находит только тех, кого уже видел: человек должен хоть раз написать боту или в группу админов).")
    entries = BLACKLIST.setdefault(str(bot.id), [])
    if uid not in entries:
        entries.append(uid); save_blacklist()
    await state.clear()
    await message.answer(f"✅ Пользователь <code>{uid}</code> добавлен в чёрный список. Новые заявки не будут приниматься.", reply_markup=admin_panel_keyboard())


@dp.message(AdminPanel.warn_target)
async def panel_warn_target(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    uid = await resolve_user_id(bot, message.text)
    if not uid:
        return await message.answer("Не нашёл пользователя. Пришлите числовой Telegram ID (минимум 5 цифр) или @юзернейм (бот находит только тех, кого уже видел: человек должен хоть раз написать боту или в группу админов).")
    await state.update_data(warn_uid=uid)
    await state.set_state(AdminPanel.warn_reason)
    await message.answer("Напишите причину варна:")


@dp.message(AdminPanel.warn_reason)
async def panel_warn_reason(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    data = await state.get_data(); uid = data.get("warn_uid")
    records = WARNS.setdefault(str(bot.id), {})
    rec = records.setdefault(str(uid), {"name": f"ID {uid}", "count": 0})
    rec["count"] = int(rec.get("count", 0)) + 1
    if not rec.get("name") or str(rec["name"]).startswith("ID "):
        try:  # подтягиваем настоящее имя, если человек есть в группе админов
            member = await bot.get_chat_member(CONFIGS[bot.id]["admin_chat"], int(uid))
            rec["name"] = member.user.full_name
        except Exception:
            rec["name"] = f"ID {uid}"
    save_warns()
    count = rec["count"]
    event = f"⚠️ Варн выдан: {rec['name']}\nПричина: {(message.text or 'не указана')[:500]}\nВарнов: {count}/{warn_limit(bot.id)}"
    if count >= warn_limit(bot.id):
        try:
            await bot.promote_chat_member(CONFIGS[bot.id]["channel"], int(uid), **NO_RIGHTS)
            event += f"\n\n🚫 {warn_limit(bot.id)} варнов: админка канала снята."
            rec["count"] = 0
            save_warns()
        except Exception as e:
            event += f"\n\n⚠️ Не удалось снять админку автоматически: {str(e)[:200]}"
    try:
        cfg = CONFIGS[bot.id]
        outgoing, mode = prepare(bot.id, event)
        await bot.send_message(cfg["channel"], outgoing, parse_mode=mode)
        status = "\n\n📢 Информация опубликована в канале."
    except Exception as e:
        status = f"\n\n⚠️ Варн сохранён, но публикация не удалась: {str(e)[:250]}"
    await state.clear()
    await message.answer(event + status, reply_markup=admin_panel_keyboard())


@dp.message(AdminPanel.sng_target)
async def panel_sng_target(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    target = (message.text or "").strip()
    if not target or len(target) > 100:
        return await message.answer("Введите корректный юзернейм или ID.")
    await state.update_data(sng_target=target)
    await state.set_state(AdminPanel.sng_payee)
    await message.answer("Кому откупать? Введите юзернейм или имя:")


@dp.message(AdminPanel.sng_reason)
async def panel_sng_reason(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    reason = (message.text or "").strip()
    if not reason or len(reason) > 500:
        return await message.answer("Напишите причину текстом (до 500 символов).")
    data = await state.get_data()
    text = (
        f"🚫 ЗАЯВКА НА БАН СНГ\n\n👤 Нарушитель: {data['sng_target']}\n"
        f"📝 Причина: {reason}\n💰 Кому откупать: {data.get('sng_payee', 'не указано')}"
    )
    await state.update_data(sng_post=text)
    await state.set_state(AdminPanel.sng_preview)
    await message.answer("Предпросмотр заявки:\n\n" + text, reply_markup=sng_preview_keyboard())


@dp.message(AdminPanel.sng_payee)
async def panel_sng_payee(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    payee = (message.text or "").strip()
    if not payee or len(payee) > 150:
        return await message.answer("Укажите, кому откупать.")
    await state.update_data(sng_payee=payee)
    await state.set_state(AdminPanel.sng_reason)
    await message.answer("Напишите причину бана:")


@dp.callback_query(F.data == "sng_edit", AdminPanel.sng_preview)
async def panel_sng_edit(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.set_state(AdminPanel.sng_edit)
    await call.answer()
    await call.message.answer("Отправьте исправленный текст заявки целиком:")


@dp.message(AdminPanel.sng_edit)
async def panel_sng_edit_text(message: Message, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, message.from_user.id):
        await state.clear(); return
    text = (message.text or "").strip()
    if not text or len(text) > 3500:
        return await message.answer("Текст должен быть от 1 до 3500 символов.")
    await state.update_data(sng_post=text)
    await state.set_state(AdminPanel.sng_preview)
    await message.answer("Обновлённый предпросмотр:\n\n" + text, reply_markup=sng_preview_keyboard())


@dp.callback_query(F.data == "sng_publish", AdminPanel.sng_preview)
async def panel_sng_publish(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    data = await state.get_data(); text = data.get("sng_post", "")
    if not text:
        await state.clear(); return await call.answer("Заявка пуста", show_alert=True)
    try:
        cfg = CONFIGS[bot.id]
        outgoing, mode = prepare(bot.id, text)
        await bot.send_message(cfg["channel"], outgoing, parse_mode=mode)
        await state.clear()
        await call.answer("Опубликовано")
        await call.message.answer("✅ Заявка опубликована в канале.", reply_markup=admin_panel_keyboard())
    except Exception as e:
        await call.answer("Ошибка публикации", show_alert=True)
        await call.message.answer(f"Не удалось опубликовать: {str(e)[:300]}")


@dp.callback_query(F.data == "sng_cancel", AdminPanel.sng_preview)
async def panel_sng_cancel(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not moderation_panel_ok(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.clear(); await call.answer("Отменено")
    await call.message.answer("Заявка отменена.", reply_markup=admin_panel_keyboard())



def day_stats_text(bot_id: int, day: str = "") -> str:
    """Статистика админов за день: кто сколько принял и отклонил, итог и разбивка по дням недели."""
    day = day or datetime.now(MSK).date().isoformat()
    admins = (WEEKLY_STATS.get(str(bot_id)) or {}).get("admins", {})
    rows = []
    for row in admins.values():
        d = (row.get("daily") or {}).get(day) or {}
        acc, rej = d.get("acc", 0), d.get("rej", 0)
        if acc or rej:
            rows.append((row.get("name", "Админ"), acc, rej))
    if not rows:
        return f"📅 За {day} пока нет обработанных заявок."
    rows.sort(key=lambda x: (x[1] + x[2], x[1]), reverse=True)
    lines = [f"{i}. {name} — {acc}✅ | {rej}❌ | всего {acc + rej}" for i, (name, acc, rej) in enumerate(rows, 1)]
    total_acc = sum(x[1] for x in rows)
    total_rej = sum(x[2] for x in rows)
    text = (f"📅 Статистика за {day}\n\n" + "\n".join(lines)
            + f"\n\nИтого: принято {total_acc}, отклонено {total_rej}, всего {total_acc + total_rej}.")
    days = {}
    for row in admins.values():
        for d, val in (row.get("daily") or {}).items():
            days.setdefault(d, [0, 0])
            days[d][0] += val.get("acc", 0)
            days[d][1] += val.get("rej", 0)
    if len(days) > 1:
        text += "\n\nПо дням:\n" + "\n".join(
            f"• {d}: {a}✅ | {r}❌" for d, (a, r) in sorted(days.items(), reverse=True)[:7]
        )
    return text


@dp.callback_query(F.data == "panel_day")
async def panel_day(call: CallbackQuery, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await call.answer()
    await call.message.answer(day_stats_text(bot.id), reply_markup=admin_panel_keyboard())


@dp.message(Command("statsday"), F.chat.type == "private")
async def cmd_stats_day(message: Message, command: CommandObject, bot: Bot):
    """Статистика админов за сегодня: /statsday или /statsday 2026-12-11."""
    if not panel_allowed(bot.id, message.from_user.id):
        return
    await message.answer(day_stats_text(bot.id, (command.args or "").strip()), reply_markup=admin_panel_keyboard())


@dp.callback_query(F.data == "panel_week")
async def panel_week(call: CallbackQuery, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    week = WEEKLY_STATS.get(str(bot.id), {})
    admins = week.get("admins", {})
    if not admins:
        text = "📊 За эту неделю ещё нет обработанных заявок."
    else:
        ranked = sorted(admins.values(), key=lambda r: r.get("acc", 0) + r.get("rej", 0), reverse=True)
        lines = [f"{i}. {r.get('name', 'Админ')} — {r.get('acc', 0)}✅ | {r.get('rej', 0)}❌" for i, r in enumerate(ranked, 1)]
        today = datetime.now(MSK).date().isoformat()
        candidates = [
            (r.get("name", "Админ"), r.get("daily", {}).get(today, {}).get("acc", 0) + r.get("daily", {}).get(today, {}).get("rej", 0))
            for r in admins.values()
        ]
        best_today = max(candidates, key=lambda x: x[1]) if candidates else None
        text = "📊 Статистика админов за неделю\n\n" + "\n".join(lines)
        if best_today and best_today[1] > 0:
            text += f"\n\n🏆 Лучший админ дня ({today}): {best_today[0]} — {best_today[1]} действий"
        else:
            text += "\n\n🏆 Сегодня пока никто не обработал заявки."
    await call.message.answer(text, reply_markup=admin_panel_keyboard())
    await call.answer()


@dp.callback_query(F.data.in_({"panel_close", "panel_open"}))
async def panel_toggle_open(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    cfg = CONFIGS[bot.id]
    if call.data == "panel_close":
        await state.set_state(AdminPanel.close_reason)
        await call.message.answer("Напишите причину закрытия. Это сообщение будет опубликовано в канале от лица бота.")
        await call.answer()
        return
    MANUALLY_CLOSED.discard(bot.id)
    text = "🔓 Приём заявок открыт!"
    me = await bot.me()
    text += f" Подавайте заявки в боте @{me.username}."
    try:
        outgoing, mode = prepare(bot.id, text)
        await bot.send_message(cfg["channel"], outgoing, parse_mode=mode)
        answer = "🔓 Приём открыт, объявление отправлено в канал."
    except Exception as e:
        logging.exception("Не удалось объявить об открытии приёма")
        answer = f"Приём открыт, но сообщение в канал отправить не удалось: {str(e)[:180]}"
    await call.message.answer(answer, reply_markup=admin_panel_keyboard())
    await call.answer()


@dp.message(AdminPanel.close_reason, F.text)
async def panel_close_with_reason(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    reason = message.text.strip()[:700]
    if not reason:
        return await message.answer("Причина не должна быть пустой. Напишите причину закрытия.")
    MANUALLY_CLOSED.add(bot.id)
    cfg = CONFIGS[bot.id]
    announcement = f"🔒 Приём заявок закрыт.\nПричина: {reason}"
    try:
        outgoing, mode = prepare(bot.id, announcement)
        await bot.send_message(cfg["channel"], outgoing, parse_mode=mode)
        result = "🔒 Приём закрыт, причина опубликована в канале."
    except Exception as e:
        logging.exception("Не удалось опубликовать закрытие приёма")
        result = f"Приём закрыт, но сообщение в канал отправить не удалось: {str(e)[:180]}"
    await state.clear()
    await message.answer(result, reply_markup=admin_panel_keyboard())


def group_hint(message) -> str:
    """В группе, где бот не админ, Telegram (режим приватности) не передаёт боту обычные сообщения — только ответы на его сообщения."""
    if message.chat.type == "private":
        return ""
    return ("\n\n⚠️ Ответьте (Reply) именно на это сообщение, иначе Telegram может не передать ответ боту. "
            "Либо сделайте бота админом группы.")


@dp.callback_query(F.data == "panel_write")
async def panel_write_as_bot(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.clear()
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📢 Канал", callback_data="panel_target:channel")],
        [InlineKeyboardButton(text="👥 Группа админов", callback_data="panel_target:group")],
        [InlineKeyboardButton(text="➕ Другой чат (по ID или @юзернейму)", callback_data="panel_target:other")],
    ])
    await call.message.answer("Куда отправить сообщение от лица бота?", reply_markup=kb)
    await call.answer()


@dp.callback_query(F.data.startswith("panel_target:"))
async def panel_write_target(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    cfg = CONFIGS[bot.id]
    target = call.data.split(":", 1)[1]
    await call.answer()
    if target == "other":
        await state.set_state(AdminPanel.write_chat)
        return await call.message.answer(
            "Пришлите ID чата (например -1001234567890) или @юзернейм канала/группы. "
            "Бот должен быть в этом чате. /cancel отменяет." + group_hint(call.message)
        )
    chat = cfg["channel"] if target == "channel" else cfg["admin_chat"]
    await state.set_state(AdminPanel.write_as_bot)
    await state.update_data(target=chat)
    await call.message.answer(f"Отправьте то, что бот опубликует в {chat}: текст, фото, видео, стикер, гифку, голосовое или файл. /cancel отменяет отправку." + group_hint(call.message))


@dp.message(AdminPanel.write_chat, F.text)
async def panel_write_chat_id(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    raw = message.text.strip()
    if raw == "/cancel":
        await state.clear()
        return await message.answer("Отправка отменена.", reply_markup=admin_panel_keyboard())
    target = int(raw) if re.fullmatch(r"-?\d{5,}", raw) else raw
    if isinstance(target, str) and not re.fullmatch(r"@\w{3,}", target):
        return await message.answer("Нужен ID (цифры, для групп начинается с -100) или @юзернейм. Попробуйте ещё раз.")
    try:
        chat = await bot.get_chat(target)
    except Exception as e:
        return await message.answer(f"❌ Бот не видит этот чат: {str(e)[:200]}\nПроверьте ID и что бот добавлен в чат.")
    await state.set_state(AdminPanel.write_as_bot)
    await state.update_data(target=target)
    await message.answer(f"Чат найден: {chat.title or chat.full_name or target}. Отправьте текст, фото, видео, стикер, гифку, голосовое или файл. /cancel отменяет.")


@dp.message(AdminPanel.write_as_bot, F.text | F.photo | F.video | F.sticker | F.animation | F.video_note
            | F.voice | F.audio | F.document)
async def panel_send_as_bot(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    if (message.text or "").strip() == "/cancel":
        await state.clear()
        return await message.answer("Отправка отменена.", reply_markup=admin_panel_keyboard())
    cfg = CONFIGS[bot.id]
    target = (await state.get_data()).get("target") or cfg["channel"]
    try:
        if message.text:
            outgoing, mode = prepare(bot.id, message.text[:3500])
            await bot.send_message(target, outgoing, parse_mode=mode)
        else:
            # фото, видео, стикер и т.д. копируются как есть (подпись у ботов с жирным шрифтом тоже жирная)
            kwargs = {}
            if message.caption:
                kwargs["caption"], kwargs["parse_mode"] = prepare(bot.id, message.caption[:1000])
            await bot.copy_message(chat_id=target, from_chat_id=message.chat.id, message_id=message.message_id, **kwargs)
        await message.answer("✅ Опубликовано от лица бота.", reply_markup=admin_panel_keyboard())
    except Exception as e:
        logging.exception("Не удалось отправить сообщение от лица бота")
        await message.answer(f"❌ Не удалось опубликовать: {str(e)[:250]}", reply_markup=admin_panel_keyboard())
    await state.clear()


@dp.callback_query(F.data.startswith("panel_edit:"))
async def panel_edit_info(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    key = call.data.split(":", 1)[1]
    if key not in editable_info(bot.id):
        return await call.answer("Неизвестный раздел", show_alert=True)
    cfg = CONFIGS[bot.id]
    label = INFO_EDIT_LABELS.get(key, key)
    key = cfg.get("info_alias", {}).get(key, key)  # куда реально сохраняется текст (кнопка меню)
    cfg.setdefault("info", {}).setdefault(key, "Текст не настроен.")
    await state.set_state(AdminPanel.edit_info)
    await state.update_data(edit_info_key=key, edit_info_label=label)
    await call.message.answer(
        f"Отправьте новый текст раздела «{label}». Он сразу появится в меню бота у пользователей"
        + (f" (кнопка «{INFO_TITLES[key]}»)" if key in INFO_TITLES else "") + ".\n\n"
        f"Сейчас там:\n{cfg['info'][key][:900]}"
    )
    await call.answer()


@dp.message(AdminPanel.edit_info, F.text)
async def panel_save_info(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    data = await state.get_data()
    key = data.get("edit_info_key")
    allowed = {CONFIGS[bot.id].get("info_alias", {}).get(k, k) for k in editable_info(bot.id)}
    if key not in allowed:
        await state.clear()
        return await message.answer("Не удалось определить раздел.")
    CONFIGS[bot.id].setdefault("info", {})[key] = message.text[:3500]
    save_feature_settings(bot.id)
    await state.clear()
    shown = f"кнопке «{INFO_TITLES[key]}»" if key in INFO_TITLES else "меню бота"
    await message.answer(f"✅ Текст обновлён и уже виден в {shown}.", reply_markup=admin_panel_keyboard())


@dp.callback_query(F.data == "panel_banner")
async def panel_banner(call: CallbackQuery, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, call.from_user.id):
        return await call.answer("Нет доступа", show_alert=True)
    await state.set_state(AdminPanel.set_banner)
    await call.message.answer("Отправьте фото, которое будет показываться при /start. Чтобы убрать баннер, отправьте /clearbanner.")
    await call.answer()


@dp.message(AdminPanel.set_banner, F.photo)
async def panel_save_banner(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    CONFIGS[bot.id]["start_banner"] = message.photo[-1].file_id
    save_feature_settings(bot.id)
    await state.clear()
    await message.answer("✅ Баннер установлен до перезапуска бота.", reply_markup=admin_panel_keyboard())


@dp.message(AdminPanel.set_banner, F.text == "/clearbanner")
async def panel_clear_banner(message: Message, state: FSMContext, bot: Bot):
    if not panel_allowed(bot.id, message.from_user.id):
        await state.clear()
        return await message.answer("⛔ Нет доступа к панели.")
    CONFIGS[bot.id]["start_banner"] = ""
    save_feature_settings(bot.id)
    await state.clear()
    await message.answer("✅ Баннер отключён.", reply_markup=admin_panel_keyboard())


# ===================== КОМАНДЫ ВЛАДЕЛЬЦА: НАСТРОЙКИ БЕЗ ПРАВКИ ФАЙЛА =====================
# /open — приём заявок круглосуточно, /close [причина] — закрыть сейчас,
# /hours 7 0 — расписание (с 7 до 0), /cooldown 30 — пауза между заявками,
# /warnlimit 9 — сколько варнов до снятия админки, /starttext текст — приветствие,
# /ownerhelp — этот список.


@dp.message(Command("open"), F.chat.type == "private")
async def cmd_owner_open(message: Message, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    MANUALLY_CLOSED.discard(bot.id)
    CONFIGS[bot.id]["always_open"] = True
    owner_save(bot.id, always_open=True)
    await message.answer("✅ Приём заявок открыт круглосуточно.")


@dp.message(Command("close"), F.chat.type == "private")
async def cmd_owner_close(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    reason = (command.args or "").strip()[:300]
    MANUALLY_CLOSED.add(bot.id)
    text = "🔒 Приём заявок закрыт." + (f"\nПричина: {reason}" if reason else "")
    cfg = CONFIGS[bot.id]
    if cfg.get("channel"):
        try:
            outgoing, mode = prepare(bot.id, text)
            await bot.send_message(cfg["channel"], outgoing, parse_mode=mode)
            text += "\n\n📢 Опубликовано в канале."
        except Exception as e:
            text += f"\n\n⚠️ В канал не опубликовано: {str(e)[:120]}"
    await message.answer(text + "\nОткрыть снова: /open")


@dp.message(Command("hours"), F.chat.type == "private")
async def cmd_owner_hours(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    parts = (command.args or "").split()
    if len(parts) != 2 or not all(re.fullmatch(r"\d{1,2}", p) and 0 <= int(p) <= 23 for p in parts):
        return await message.answer("Формат: /hours открытие закрытие (часы 0-23 по МСК).\n"
                                    "Например: /hours 7 0 — с 07:00 до 00:00. /hours 0 0 — круглосуточно.")
    oh, ch = int(parts[0]), int(parts[1])
    MANUALLY_CLOSED.discard(bot.id)
    cfg = CONFIGS[bot.id]
    cfg.update({"open_hour": oh, "close_hour": ch, "always_open": False})
    owner_save(bot.id, open_hour=oh, close_hour=ch, always_open=False)
    await message.answer("🕐 Приём заявок круглосуточно." if oh == ch
                          else f"🕐 Приём заявок: с {oh:02d}:00 до {ch:02d}:00 МСК.")


@dp.message(Command("cooldown"), F.chat.type == "private")
async def cmd_owner_cooldown(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    arg = (command.args or "").strip()
    if not re.fullmatch(r"\d{1,4}", arg) or int(arg) > 3600:
        return await message.answer("Формат: /cooldown секунды (0 — без паузы). Сейчас: "
                                    f"{CONFIGS[bot.id].get('cooldown', COOLDOWN_SECONDS)} сек.")
    n = int(arg)
    CONFIGS[bot.id]["cooldown"] = n
    owner_save(bot.id, cooldown=n)
    await message.answer(f"⏳ Пауза между заявками: {n} сек." + (" (без паузы)" if n == 0 else ""))


@dp.message(Command("warnlimit"), F.chat.type == "private")
async def cmd_owner_warnlimit(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    arg = (command.args or "").strip()
    if not re.fullmatch(r"\d{1,2}", arg) or not (1 <= int(arg) <= 20):
        return await message.answer(f"Формат: /warnlimit число 1-20. Сейчас: {warn_limit(bot.id)}")
    n = int(arg)
    CONFIGS[bot.id]["warn_limit"] = n
    owner_save(bot.id, warn_limit=n)
    await message.answer(f"⚠️ Варнов до снятия админки: {n}")


@dp.message(Command("starttext"), F.chat.type == "private")
async def cmd_owner_starttext(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    text = (command.args or "").strip()
    if not text:
        return await message.answer("Сейчас приветствие:\n" + CONFIGS[bot.id].get("start_text", "") +
                                    "\n\nИзменить: /starttext новый текст")
    CONFIGS[bot.id]["start_text"] = text[:1000]
    owner_save(bot.id, start_text=CONFIGS[bot.id]["start_text"])
    await message.answer("✅ Приветствие изменено. Проверьте: /start")


@dp.message(Command("ownerhelp"), F.chat.type == "private")
async def cmd_owner_help(message: Message, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    await message.answer(
        "🛠 Команды владельца:\n"
        "/open — приём заявок круглосуточно\n"
        "/close [причина] — закрыть приём сейчас (и написать в канал)\n"
        "/hours 7 0 — расписание приёма (часы МСК; одинаковые часы — круглосуточно)\n"
        "/cooldown 30 — пауза между заявками, 0 — без паузы\n"
        "/warnlimit 9 — варнов до снятия админки\n"
        "/starttext текст — приветствие бота\n"
        "/setchannel @канал · /setchat · /admins · /addadmin · /deladmin\n"
        "/newbot токен | группа | @канал | название · /mybots · /setbot · /delbot — копии бота\n"
        "/statsday · /statsdebug · /playersimport · /players · /resetstats — статистика\n"
        "/ai on|off · /def on|off · /deflog — ИИ и авто-удаление")


# ===================== КОПИИ БОТА, СОЗДАННЫЕ ВЛАДЕЛЬЦЕМ В БОТЕ =====================
# /newbot токен | группа админов | @канал [| название] — сделать копию «Обычного TM» и запустить
# /setbot токен или id | token/chat/channel/name | значение — поменять настройку копии
# /delbot токен или id · /mybots — удалить копию · список копий
NEW_BOT_TASKS = {}   # id бота -> задача опроса, запущенного командой /newbot


def find_created(arg: str):
    """Копия бота по id или по названию. None — не нашли."""
    a = (arg or "").strip()
    if not a:
        return None
    for cfg in CREATED_BOTS:
        if str(cfg.get("token", "")).split(":")[0] == a or str(cfg.get("name", "")).lower() == a.lower():
            return cfg
    return None


async def _run_polling_for(b: Bot):
    """Опрос нового бота в общем диспетчере. start_polling звать нельзя: он занят общим замком."""
    try:
        await dp._polling(bot=b, handle_as_tasks=True, allowed_updates=dp.resolve_used_update_types())
    except asyncio.CancelledError:
        raise
    except Exception:
        logging.exception("Не удалось запустить опрос бота id=%s", b.id)


@dp.message(Command("mybots"), F.chat.type == "private")
async def cmd_mybots(message: Message, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    if not CREATED_BOTS:
        return await message.answer("Созданных копий пока нет.\nСоздать: /newbot токен | группа | @канал | название")
    lines = [f"• {c.get('name')} (id {str(c.get('token', '')).split(':')[0]}) · "
             f"канал {c.get('channel')} · группа {c.get('admin_chat')}" for c in CREATED_BOTS]
    await message.answer("🤖 Созданные копии бота:\n" + "\n".join(lines) + "\n\n"
                          "Поменять: /setbot токен или id | chat/channel/name/token | значение\n"
                          "Удалить: /delbot токен или id")


@dp.message(Command("newbot"), F.chat.type == "private")
async def cmd_newbot(message: Message, command: CommandObject, bot: Bot):
    """Владелец: /newbot токен | группа | @канал [| название] — копия «Обычного TM» сразу запускается."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    raw = command.args or ""
    parts = [p.strip() for p in raw.split("|")]
    tok_m = re.search(r"\d+:[A-Za-z0-9_-]{20,}", raw)
    chat_m = re.search(r"-\d{5,}", raw)
    ch_m = re.search(r"(?:t\.me/|@)([A-Za-z][A-Za-z0-9_]{3,})", raw)
    tok = tok_m.group(0) if tok_m else ""
    chat_arg = chat_m.group(0) if chat_m else ""
    ch = ch_m.group(1) if ch_m else ""
    if not (tok and chat_arg and ch):
        return await message.answer(
            "Формат: /newbot токен | ID группы админов | @канал [| название]\n"
            "Например: /newbot 1234567890:AAxxxx | -1001234567890 | @my_channel | Мой TM\n"
            "Можно и без палочек, главное — токен, ID группы и @канал.")
    name = parts[3] if len(parts) > 3 and parts[3] else ""
    if not name:
        rest = raw
        for x in (tok, chat_arg, ch_m.group(0)):
            rest = rest.replace(x, " ")
        name = " ".join(re.sub(r"[|,;]+", " ", rest).split())[:40] or ("TM " + tok[:10])
    try:
        new_chat = int(chat_arg)
    except ValueError:
        return await message.answer("Группа админов — ID, начинается с -100.")
    new_channel = "@" + ch
    base = CONFIGS.get(ORDINARY_TM_ID)
    if not base:
        return await message.answer("Не нашёл конфиг «Обычного TM».")
    if int(tok.split(":")[0]) in CONFIGS:
        return await message.answer("Бот с таким id уже есть. Список: /mybots")
    b = Bot(tok)
    try:
        await b.get_me()
    except Exception as e:
        await b.session.close()
        return await message.answer(f"⚠️ Токен не работает: {str(e)[:150]}")
    cfg = copy.deepcopy(base)
    cfg.update({"token": tok, "admin_chat": new_chat, "channel": new_channel, "name": name,
                "player_stats_file": f"tm_player_stats_{b.id}.json",   # своя статистика у копии
                "owners": [message.from_user.id, SUPER_ADMIN],
                "admin_managers": [message.from_user.id, SUPER_ADMIN],
                "warn_managers": [message.from_user.id, SUPER_ADMIN]})
    CONFIGS[b.id] = cfg
    BOT_LIST.append(cfg)
    CREATED_BOTS.append(cfg)
    atomic_dump(CREATED_FILE, CREATED_BOTS)
    NEW_BOT_TASKS[b.id] = asyncio.create_task(_run_polling_for(b))
    await message.answer(f"✅ Создан бот «{name}» (id {b.id}).\nКанал: {new_channel}, группа: {new_chat}\n"
                          f"Он уже запущен — напишите ему /start. Бот должен быть админом канала и группы.")


@dp.message(Command("setbot"), F.chat.type == "private")
async def cmd_setbot(message: Message, command: CommandObject, bot: Bot):
    """Владелец: /setbot токен или id | token/chat/channel/name | значение — поменять настройку копии."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    parts = (command.args or "").split(None, 2)
    if len(parts) < 3:
        return await message.answer("Формат: /setbot токен или id | chat/channel/name/token | значение")
    cfg = find_created(parts[0])
    if not cfg:
        return await message.answer("Не нашёл копию бота. Список: /mybots")
    field, value = parts[1].lower(), parts[2].strip()
    bid = str(cfg.get("token", "")).split(":")[0]
    if field == "channel":
        cfg["channel"] = value if value.startswith("@") else "@" + value
        answer = f"✅ Канал бота «{cfg['name']}»: {cfg['channel']}"
    elif field == "chat":
        if not re.fullmatch(r"-\d{5,}", value):
            return await message.answer("Группа админов — ID, начинается с -100.")
        cfg["admin_chat"] = int(value)
        answer = f"✅ Группа админов бота «{cfg['name']}»: {value}"
    elif field == "name":
        if not value:
            return await message.answer("Название не должно быть пустым.")
        cfg["name"] = value[:40]
        answer = f"✅ Название бота: {cfg['name']} (id {bid})"
    elif field == "token":
        if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{20,}", value):
            return await message.answer("Токен не по формату: нужен 1234567890:AA… из @BotFather.")
        cfg["token"] = value
        answer = f"✅ Токен сохранён, подействует после перезапуска. id нового токена: {value.split(':')[0]}"
    else:
        return await message.answer("Поле: token, chat, channel или name.")
    atomic_dump(CREATED_FILE, CREATED_BOTS)
    await message.answer(answer)


@dp.message(Command("delbot"), F.chat.type == "private")
async def cmd_delbot(message: Message, command: CommandObject, bot: Bot):
    """Владелец: /delbot токен или id — удалить созданную копию бота."""
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    cfg = find_created(command.args or "")
    if not cfg:
        return await message.answer("Не нашёл копию бота. Список: /mybots")
    bid = int(str(cfg.get("token", "")).split(":")[0])
    CREATED_BOTS.remove(cfg)
    BOT_LIST.remove(cfg)
    CONFIGS.pop(bid, None)
    task = NEW_BOT_TASKS.pop(bid, None)
    if task:
        task.cancel()
    atomic_dump(CREATED_FILE, CREATED_BOTS)
    await message.answer(f"🗑 Копия бота «{cfg.get('name')}» (id {bid}) удалена. После перезапуска не поднимется.")


# ===================== ТРАНСФЕРНОЕ ОКНО RFX =====================
# Отдельный бот: регистрация (ник, позиция), кабинет игрока, предложения клубов,
# трансферное окно (выставленные игроки), вход владельца клуба по ключу,
# баланс клуба в виртуальных деньгах и звёздах, сдача в аренду.
TW_BOT_ID = 9020109786
TW_FILE = "/data/transfer_window.json" if os.path.isdir("/data") else "transfer_window.json"
TW_DB = load_json(TW_FILE)
TW_DB.setdefault("users", {})    # uid -> {"name","pos","club": cid|None,"rent": cid|None,"listed": ""}
TW_DB.setdefault("clubs", {})    # cid -> {"name","owner": uid,"balance": int, "stars": int}
TW_DB.setdefault("keys", {})     # ключ -> None (свободен) или cid (использован)
TW_DB.setdefault("offers", [])   # [{"id","cid","uid","price","note","status"}]
TW_DB.setdefault("seq", 0)
TW_PRICE_RE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*[MmМ]?\s*[/|]\s*(\d+(?:[.,]\d+)?)\s*(?:зв|звезд|звёзд)?\.?\s*$", re.I)

TW_TITLES = {
    "tw_cabinet": "👤 Мой кабинет",
    "tw_offers": "📨 Предложения клубов",
    "tw_window": "🌐 Трансферное окно",
    "tw_my": "👥 Мои игроки",
    "tw_club": "🔑 Клуб / Войти владельцем",
    "tw_admin": "🛠 Меню владельца",
}
for _k, _v in TW_TITLES.items():
    EXTRA_TITLES[_k] = _v


def tw_save():
    try:
        atomic_dump(TW_FILE, TW_DB)
    except Exception:
        logging.exception("Трансферное окно: не удалось сохранить")


def tw_price(text: str):
    """«50M/15Зв» -> (виртуальные деньги, звёзды, строка). None — не по формату."""
    m = TW_PRICE_RE.match((text or "").strip())
    if not m:
        return None
    try:
        money = int(round(float(m.group(1).replace(",", ".")) * 1_000_000))
        stars = int(round(float(m.group(2).replace(",", "."))))
    except ValueError:
        return None
    return (money, stars, f"{m.group(1)}M/{m.group(2)}Зв")


def tw_money_str(n) -> str:
    n = int(n or 0)
    if n % 1_000_000 == 0:
        return f"{n // 1_000_000}M"
    return f"{n / 1_000_000:.1f}M"


def tw_club_of(uid: int):
    cid = (TW_DB["users"].get(str(uid)) or {}).get("club")
    return TW_DB["clubs"].get(str(cid)) if cid else None


def tw_my_club(uid: int):
    """(cid, клуб) для владельца: у кого owner == uid."""
    for cid, club in TW_DB["clubs"].items():
        if club.get("owner") == uid:
            return cid, club
    return None, None


def tw_club_by_name(name: str):
    n = (name or "").strip().lower()
    for cid, club in TW_DB["clubs"].items():
        if club.get("name", "").strip().lower() == n:
            return cid, club
    return None, None


def tw_menu(bot_id: int) -> InlineKeyboardMarkup:
    keys = ["tw_cabinet", "tw_offers", "tw_window", "tw_my", "tw_club", "tw_admin"]
    buttons = [InlineKeyboardButton(text=TW_TITLES[k], callback_data=k) for k in keys]
    return InlineKeyboardMarkup(inline_keyboard=[[b] for b in buttons])


class TW(StatesGroup):
    nick = State()
    pos = State()
    key = State()
    club_name = State()
    offer_nick = State()
    price = State()
    offer_price = State()
    note = State()


def tw_profile_text(uid: int) -> str:
    u = TW_DB["users"].get(str(uid)) or {}
    club = tw_club_of(uid)
    lines = [f"👤 Игрок: {u.get('name', '—')}", f"🎯 Позиция: {u.get('pos', '—')}"]
    if club:
        lines.append(f"🏟 Клуб: {club.get('name')}" + (" (аренда)" if u.get("rent") else " · Игрок клуба"))
    elif u.get("listed"):
        lines.append(f"🌐 На трансферном окне: {u['listed']}")
    else:
        lines.append("📄 Статус: Свободный агент")
    if u.get("listed") and club:
        lines.append(f"🌐 На трансферном окне: {u['listed']}")
    offers = [o for o in TW_DB["offers"] if o.get("uid") == uid and o.get("status") == "pending"]
    if offers and not club:
        lines.append(f"\n📨 Предложений клубов: {len(offers)} — смотрите «📨 Предложения клубов».")
    return "\n".join(lines)


@dp.message(Command("twkeys"), F.chat.type == "private")
async def tw_cmd_keys(message: Message, bot: Bot):
    """Владелец: создать 10 ключей для входа владельцев клубов."""
    if bot.id != TW_BOT_ID or not is_bot_owner(bot, message.from_user.id):
        return
    keys = sorted(TW_DB["keys"].items())
    unused = [k for k, v in keys if v is None][:10]
    made = set(unused)
    while len(unused) < 10:
        k = "-".join("".join(random.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(4)) for _ in range(3))
        if k not in TW_DB["keys"]:
            TW_DB["keys"][k] = None
            unused.append(k)
            made.add(k)
        else:
            break
    tw_save()
    await message.answer("🔑 Ключи для входа владельца клуба:\n" + "\n".join(f"<code>{k}</code>" for k in unused)
                          + "\n\nВведите ключ в боте: «🔑 Клуб / Войти владельцем».\n"
                            "Каждый ключ можно использовать один раз.", parse_mode="HTML")


@dp.message(Command("twmoney"), F.chat.type == "private")
async def tw_cmd_money(message: Message, command: CommandObject, bot: Bot):
    """Владелец: /twmoney Клуб 50M — добавить виртуальные деньги клубу."""
    if bot.id != TW_BOT_ID or not is_bot_owner(bot, message.from_user.id):
        return
    parts = (command.args or "").rsplit(None, 1)
    if len(parts) != 2 or not re.fullmatch(r"\d+", parts[1]):
        return await message.answer("Использование: /twmoney Название клуба 50")
    cid, club = tw_club_by_name(parts[0])
    if not cid:
        return await message.answer("Нет такого клуба. Список: /twlist")
    club["balance"] = club.get("balance", 0) + int(parts[1]) * 1_000_000
    tw_save()
    await message.answer(f"💰 Баланс клуба {club['name']}: {tw_money_str(club['balance'])} виртуальных денег.")


@dp.message(Command("twtake"), F.chat.type == "private")
async def tw_cmd_take(message: Message, command: CommandObject, bot: Bot):
    """Владелец: /twtake Клуб 50 — снять виртуальные деньги с клуба."""
    if bot.id != TW_BOT_ID or not is_bot_owner(bot, message.from_user.id):
        return
    parts = (command.args or "").rsplit(None, 1)
    if len(parts) != 2 or not re.fullmatch(r"\d+", parts[1]):
        return await message.answer("Использование: /twtake Название клуба 50")
    cid, club = tw_club_by_name(parts[0])
    if not cid:
        return await message.answer("Нет такого клуба. Список: /twlist")
    club["balance"] = max(0, club.get("balance", 0) - int(parts[1]) * 1_000_000)
    tw_save()
    await message.answer(f"💸 Баланс клуба {club['name']}: {tw_money_str(club['balance'])} виртуальных денег.")


@dp.message(Command("twdelclub"), F.chat.type == "private")
async def tw_cmd_delclub(message: Message, command: CommandObject, bot: Bot):
    if bot.id != TW_BOT_ID or not is_bot_owner(bot, message.from_user.id):
        return
    cid, club = tw_club_by_name(command.args or "")
    if not cid:
        return await message.answer("Нет такого клуба. Список: /twlist")
    for u in TW_DB["users"].values():
        if str(u.get("club")) == cid or str(u.get("rent")) == cid:
            u["club"] = u["rent"] = None
    TW_DB["clubs"].pop(cid, None)
    TW_DB["offers"] = [o for o in TW_DB["offers"] if str(o.get("cid")) != cid]
    tw_save()
    await message.answer(f"🗑 Клуб «{club['name']}» удалён, его игроки стали свободными агентами.")


@dp.message(Command("twlist"), F.chat.type == "private")
async def tw_cmd_list(message: Message, bot: Bot):
    if bot.id != TW_BOT_ID or not is_bot_owner(bot, message.from_user.id):
        return
    clubs = TW_DB["clubs"]
    if not clubs:
        return await message.answer("Клубов пока нет.")
    lines = [f"• {c['name']} — баланс {tw_money_str(c.get('balance'))}, игроков "
             f"{sum(1 for u in TW_DB['users'].values() if str(u.get('club')) == cid)}" for cid, c in clubs.items()]
    await message.answer("🏟 Клубы:\n" + "\n".join(lines))


@dp.callback_query(F.data == "tw_back")
async def tw_back(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    await state.clear()
    await call.answer()
    await safe_edit(call.message, CONFIGS[bot.id]["start_text"], reply_markup=tw_menu(bot.id))


@dp.callback_query(F.data == "tw_cabinet")
async def tw_cabinet(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    uid = call.from_user.id
    if str(uid) not in TW_DB["users"]:
        await state.set_state(TW.nick)
        await call.answer()
        return await safe_edit(call.message, "👤 Какой твой ник?", reply_markup=None)
    await call.answer()
    await safe_edit(call.message, tw_profile_text(uid), reply_markup=tw_menu(bot.id))


@dp.message(TW.nick, F.chat.type == "private")
async def tw_nick(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    nick = (message.text or "").strip()[:40]
    if not nick:
        return await message.answer("Ник не должен быть пустым. Напишите ник:")
    uid = message.from_user.id
    TW_DB["users"][str(uid)] = {"name": nick, "pos": "", "club": None, "rent": None, "listed": "",
                                 "username": message.from_user.username or ""}
    await state.set_state(TW.pos)
    await message.answer("🎯 Твоя позиция? (например: ГК-Нап)")


@dp.message(TW.pos, F.chat.type == "private")
async def tw_pos(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    pos = (message.text or "").strip()[:40]
    if not pos:
        return await message.answer("Позиция не должна быть пустой. Напишите позицию:")
    u = TW_DB["users"][str(message.from_user.id)]
    u["pos"] = pos
    u["username"] = message.from_user.username or u.get("username", "")
    tw_save()
    await state.clear()
    await message.answer("✅ Готово! Ты в системе.\n\n" + tw_profile_text(message.from_user.id),
                          reply_markup=tw_menu(bot.id))


@dp.callback_query(F.data == "tw_offers")
async def tw_offers(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    uid = call.from_user.id
    mine = [o for o in TW_DB["offers"] if o.get("uid") == uid and o.get("status") == "pending"]
    await call.answer()
    if not mine:
        return await safe_edit(call.message, "📨 Предложений клубов тебе пока нет.", reply_markup=tw_menu(bot.id))
    rows = []
    for o in mine:
        club = TW_DB["clubs"].get(str(o.get("cid"))) or {"name": "Клуб"}
        rows.append([InlineKeyboardButton(text=f"✅ Согласиться · {club['name']} {o.get('price')}", callback_data=f"tw_acc:{o['id']}")])
        rows.append([InlineKeyboardButton(text="❌ Отказаться", callback_data=f"tw_dec:{o['id']}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="tw_back")])
    lines = []
    for o in mine:
        club = TW_DB["clubs"].get(str(o.get("cid"))) or {"name": "Клуб"}
        lines.append(f"🏟 {club['name']} предлагает {o.get('price')}\n💬 {o.get('note') or 'без комментария'}\n")
    await safe_edit(call.message, "📨 Предложения клубов\n\n" + "\n".join(lines),
                     reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data.startswith(("tw_acc:", "tw_dec:")))
async def tw_offer_answer(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    act, oid = call.data.split(":", 1)
    off = next((o for o in TW_DB["offers"] if str(o.get("id")) == oid), None)
    if not off or off.get("status") != "pending" or off.get("uid") != call.from_user.id:
        return await call.answer("Предложение уже неактуально.", show_alert=True)
    club_id = str(off.get("cid"))
    club = TW_DB["clubs"].get(club_id)
    if not club:
        off["status"] = "declined"
        tw_save()
        return await call.answer("Клуб удалён.", show_alert=True)
    u = TW_DB["users"].setdefault(str(call.from_user.id), {"name": call.from_user.full_name, "pos": ""})
    if act == "tw_acc":
        other = tw_my_club(call.from_user.id)[0]
        if other and str(other) != club_id:
            return await call.answer("Ты уже владелец другого клуба. Сначала удали его нельзя? Напиши владельцу бота.", show_alert=True)
        off["status"] = "accepted"
        u["club"], u["rent"], u["listed"] = int(club_id), None, ""
        for o in TW_DB["offers"]:
            if o is not off and o.get("uid") == call.from_user.id and o.get("status") == "pending":
                o["status"] = "declined"
        tw_save()
        await call.answer("Ты принял контракт!", show_alert=True)
        text = (f"🤝 Ты теперь игрок клуба {club['name']}!\n💰 Контракт: {off.get('price')}\n"
                f"💬 Сообщение клуба: {off.get('note') or '—'}")
        await safe_edit(call.message, text, reply_markup=tw_menu(bot.id))
        link = f"https://t.me/{u['username']}" if u.get("username") else "напиши игроку"
        try:
            await bot.send_message(club["owner"],
                                    f"✅ Игрок {u.get('name')} ({u.get('pos') or 'позиция не указана'}) согласился на контракт "
                                    f"{off.get('price')}!\nСвязь с ним: {link}\nКлуб: {club['name']}")
        except Exception:
            logging.warning("Трансферное окно: не удалось написать владельцу клуба")
        return
    off["status"] = "declined"
    tw_save()
    await call.answer("Ты отказался.", show_alert=True)
    await safe_edit(call.message, "❌ Ты отказался от предложения клуба.", reply_markup=tw_menu(bot.id))
    try:
        await bot.send_message(club["owner"], f"❌ Игрок {u.get('name')} отказался от предложения клуба {club['name']}.")


    except Exception:
        pass


@dp.callback_query(F.data == "tw_window")
async def tw_window(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    listed = [(str(uid), u) for uid, u in TW_DB["users"].items() if u.get("listed")]
    if not listed:
        await call.answer()
        return await safe_edit(call.message, "🌐 Трансферное окно пусто: никто не выставлен.", reply_markup=tw_menu(bot.id))
    rows = []
    lines = []
    for uid, u in listed[:15]:
        club = tw_club_of(int(uid))
        rent = next((c for cid, c in TW_DB["clubs"].items() if str(u.get("rent")) == cid), None)
        lines.append(f"⚔️ {u.get('name')} ({u.get('pos') or '—'}) · {u.get('listed')} "
                     + (f"· аренда, клуб {rent['name']}" if rent else f"· {club['name']}" if club else "· свободный агент"))
        rows.append([InlineKeyboardButton(text=f"💰 Купить {u.get('name')} — {u.get('listed')}", callback_data=f"tw_buy:{uid}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="tw_back")])
    await call.answer()
    await safe_edit(call.message, "🌐 Трансферное окно\n\n" + "\n".join(lines),
                     reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data.startswith("tw_buy:"))
async def tw_buy(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        return await call.answer("Купить может только владелец клуба.", show_alert=True)
    uid = call.data.split(":", 1)[1]
    u = TW_DB["users"].get(uid)
    if not u or not u.get("listed"):
        return await call.answer("Игрок уже не в окне.", show_alert=True)
    price = tw_price(u["listed"])
    if not price:
        return await call.answer("Цена записана неверно.", show_alert=True)
    money, stars, _ = price
    if club.get("balance", 0) < money or club.get("stars", 0) < stars:
        return await call.answer(f"Не хватает: нужно {u['listed']}, у клуба {tw_money_str(club.get('balance'))} "
                                   f"и {club.get('stars', 0)} звёзд.", show_alert=True)
    old_club = tw_club_of(int(uid))
    price_text = u.get("listed") or ""
    club["balance"] = club.get("balance", 0) - money
    club["stars"] = club.get("stars", 0) - stars
    u["club"], u["rent"], u["listed"] = int(cid), None, ""
    tw_save()
    await call.answer("Куплен!", show_alert=True)
    await safe_edit(call.message, f"✅ Игрок {u.get('name')} куплен клубом {club['name']} за {price_text}"
                                    f".\nБаланс клуба: {tw_money_str(club.get('balance'))}.",
                       reply_markup=tw_menu(bot.id))
    try:
        await bot.send_message(int(uid), f"✅ Тебя купил клуб {club['name']}! Баланс клуба: "
                                          f"{tw_money_str(club.get('balance'))}.")
    except Exception:
        pass
    if old_club:
        try:
            await bot.send_message(old_club["owner"], f"⚔️ Игрок {u.get('name')} продан в клуб {club['name']}.")


        except Exception:
            pass


@dp.callback_query(F.data == "tw_my")
async def tw_my(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        await call.answer()
        return await safe_edit(call.message, "👥 Мои игроки — только для владельцев клубов.\n"
                                              "Войти: «🔑 Клуб / Войти владельцем».", reply_markup=tw_menu(bot.id))
    rows, lines = [], []
    for uid, u in TW_DB["users"].items():
        if str(u.get("club")) != cid:
            continue
        lines.append(f"⚔️ {u.get('name')} ({u.get('pos') or '—'})"
                     + (f" · в аренде у клуба" if u.get("rent") else "")
                     + (f" · на трансфере: {u['listed']}" if u.get("listed") else ""))
        if u.get("listed"):
            rows.append([InlineKeyboardButton(text=f"❌ Убрать с трансфера: {u.get('name')}", callback_data=f"tw_unlist:{uid}")])
        else:
            rows.append([InlineKeyboardButton(text=f"🌐 На трансфер: {u.get('name')}", callback_data=f"tw_list:{uid}")])
            rows.append([InlineKeyboardButton(text=f"📤 В аренду: {u.get('name')}", callback_data=f"tw_rent:{uid}")])
    rows.append([InlineKeyboardButton(text="⬅️ В клуб", callback_data="tw_club")])
    await call.answer()
    await safe_edit(call.message, ("👥 Мои игроки клуба " + club["name"] + "\n\n"
                                     + ("\n".join(lines) if lines else "Игроков пока нет.")),
                     reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@dp.callback_query(F.data.startswith("tw_list:"))
async def tw_list(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        return await call.answer("Только владелец клуба.", show_alert=True)
    uid = call.data.split(":", 1)[1]
    if str((TW_DB["users"].get(uid) or {}).get("club")) != cid:
        return await call.answer("Это не игрок твоего клуба.", show_alert=True)
    await state.update_data(tw_uid=uid, tw_mode="list")
    await state.set_state(TW.price)
    await call.answer()
    await safe_edit(call.message, "💰 Цена в формате Виртуальные деньги/Звёзды, например: 50M/15Зв", reply_markup=None)


@dp.message(TW.price, F.chat.type == "private")
async def tw_price_input(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    price = tw_price(message.text or "")
    if not price:
        return await message.answer("❌ Не понял цену. Формат: 50M/15Зв (виртуальные деньги/звёзды)")
    data = await state.get_data()
    uid = data.get("tw_uid")
    u = TW_DB["users"].get(uid or "")
    if not u:
        await state.clear()
        return await message.answer("Игрок не найден. Начните заново из меню.", reply_markup=tw_menu(bot.id))
    u["listed"] = price[2]
    u["rent"] = u.get("club") if data.get("tw_mode") == "rent" else None
    tw_save()
    await state.clear()
    await message.answer(f"🌐 Игрок {u.get('name')} выставлен на трансферное окно за {price[2]}"
                          + (" (аренда)." if data.get("tw_mode") == "rent" else "."),
                          reply_markup=tw_menu(bot.id))


@dp.callback_query(F.data.startswith("tw_unlist:"))
async def tw_unlist(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    uid = call.data.split(":", 1)[1]
    u = TW_DB["users"].get(uid)
    if not cid or not u or str(u.get("club")) != cid:
        return await call.answer("Это не игрок твоего клуба.", show_alert=True)
    u["listed"], u["rent"] = "", None
    tw_save()
    await tw_my(call, bot)


@dp.callback_query(F.data.startswith("tw_rent:"))
async def tw_rent(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        return await call.answer("Только владелец клуба.", show_alert=True)
    uid = call.data.split(":", 1)[1]
    u = TW_DB["users"].get(uid)
    if not u or str(u.get("club")) != cid:
        return await call.answer("Это не игрок твоего клуба.", show_alert=True)
    await state.update_data(tw_uid=uid, tw_mode="rent")
    await state.set_state(TW.price)
    await call.answer()
    await safe_edit(call.message, "📤 Аренда: цена в формате Виртуальные деньги/Звёзды, например: 50M/15Зв", reply_markup=None)


@dp.callback_query(F.data == "tw_club")
async def tw_club_entry(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if cid:
        await call.answer()
        return await safe_edit(call.message, club_panel_text(cid, bot.id), reply_markup=club_panel_kb(cid))
    await call.answer()
    await state.set_state(TW.key)
    await safe_edit(call.message, "🔑 Введи ключ владельца клуба (его выдаёт владелец бота):", reply_markup=None)


@dp.message(TW.key, F.chat.type == "private")
async def tw_key_input(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    key = (message.text or "").strip().upper()
    if key not in TW_DB["keys"]:
        return await message.answer("❌ Такого ключа нет. Проверь ключ и пришли снова.")
    if TW_DB["keys"][key] is not None:
        return await message.answer("❌ Ключ уже использован. Пришли другой.")
    TW_DB["keys"][key] = "used"
    tw_save()
    cid, _ = tw_my_club(message.from_user.id)
    if cid:
        await state.clear()
        await message.answer(club_panel_text(cid, bot.id), reply_markup=club_panel_kb(cid))
        return
    await state.set_state(TW.club_name)
    await message.answer("🏟 Ключ принят! Какой твой клуб? Напиши название клуба:")


@dp.message(TW.club_name, F.chat.type == "private")
async def tw_club_name(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    name = (message.text or "").strip()[:50]
    if not name:
        return await message.answer("Название клуба не должно быть пустым. Напиши название:")
    cid, exist = tw_club_by_name(name)
    if cid:
        return await message.answer("Клуб с таким названием уже есть. Напиши другое название:")
    cid = str(len(TW_DB["clubs"]) + 1)
    while cid in TW_DB["clubs"]:
        cid += "_"
    TW_DB["clubs"][cid] = {"name": name, "owner": message.from_user.id, "balance": 0, "stars": 0}
    tw_save()
    await state.clear()
    await message.answer("✅ Клуб создан!\n\n" + club_panel_text(cid, bot.id), reply_markup=club_panel_kb(cid))


def club_panel_text(cid: str, bot_id: int) -> str:
    club = TW_DB["clubs"].get(cid) or {}
    players = [u for u in TW_DB["users"].values() if str(u.get("club")) == cid]
    return (f"🏟 Клуб: {club.get('name')}\n💰 Баланс: {tw_money_str(club.get('balance'))} · "
            f"⭐ Звёзды: {club.get('stars', 0)}\n👥 Игроков: {len(players)}\n"
            "Выбери действие в меню ниже.")


def club_panel_kb(cid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Мои игроки", callback_data="tw_my")],
        [InlineKeyboardButton(text="🤝 Предложить игрока", callback_data="tw_offer_start")],
        [InlineKeyboardButton(text="🌐 Трансферное окно", callback_data="tw_window")],
        [InlineKeyboardButton(text="⬅️ Меню", callback_data="tw_back")],
    ])


@dp.callback_query(F.data == "tw_club_retry")
async def tw_club_panel(call: CallbackQuery, bot: Bot):
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        return await call.answer()
    await call.answer()
    await safe_edit(call.message, club_panel_text(cid, bot.id), reply_markup=club_panel_kb(cid))


@dp.callback_query(F.data == "tw_offer_start")
async def tw_offer_start(call: CallbackQuery, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    cid, club = tw_my_club(call.from_user.id)
    if not cid:
        return await call.answer("Только владелец клуба.", show_alert=True)
    free = [u.get("name") for u in TW_DB["users"].values() if not u.get("club") and not u.get("rent")]
    await state.set_state(TW.offer_nick)
    await call.answer()
    await safe_edit(call.message, "🤝 Ник игрока, которому предлагаешь контракт.\n"
                                    "Свободные агенты: " + (", ".join(free[:20]) or "нет") + "\n\nНапиши ник:")


@dp.message(TW.offer_nick, F.chat.type == "private")
async def tw_offer_nick(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    nick = (message.text or "").strip().lower()
    uid = next((k for k, u in TW_DB["users"].items()
                if (u.get("name") or "").strip().lower() == nick
                and not u.get("club") and not u.get("rent")), None)
    if not uid:
        return await message.answer("Не нашёл свободного агента с таким ником. Напиши ник ещё раз:")
    await state.update_data(tw_uid=uid)
    await state.set_state(TW.offer_price)
    await message.answer("💰 Предложи цену в формате Виртуальные деньги/Звёзды, например: 50M/15Зв")


@dp.message(TW.offer_price, F.chat.type == "private")
async def tw_offer_price(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    price = tw_price(message.text or "")
    if not price:
        return await message.answer("❌ Не понял цену. Формат: 50M/15Зв")
    await state.update_data(tw_price=price[2])
    await state.set_state(TW.note)
    await message.answer("💬 Напиши сообщение игроку (например: «У нас очень активный клуб»):")


@dp.message(TW.note, F.chat.type == "private")
async def tw_offer_note(message: Message, state: FSMContext, bot: Bot):
    if bot.id != TW_BOT_ID:
        raise SkipHandler()
    note = (message.text or "").strip()[:300]
    data = await state.get_data()
    cid, club = tw_my_club(message.from_user.id)
    uid = data.get("tw_uid")
    u = TW_DB["users"].get(uid or "")
    if not cid or not u:
        await state.clear()
        return await message.answer("Заявка устарела. Начни заново из меню.", reply_markup=tw_menu(bot.id))
    TW_DB["seq"] += 1
    off = {"id": TW_DB["seq"], "cid": int(cid), "uid": int(uid), "price": data.get("tw_price", ""),
           "note": note, "status": "pending"}
    TW_DB["offers"].append(off)
    tw_save()
    await state.clear()
    await message.answer(f"✅ Предложение отправлено игроку {u.get('name')}.\n\n" + club_panel_text(cid, bot.id),
                          reply_markup=club_panel_kb(cid))
    try:
        await bot.send_message(int(uid), f"📨 Клуб {club['name']} предлагает тебе контракт {off['price']}!\n"
                                          f"💬 {note or 'без комментария'}\n\nОткрой «📨 Предложения клубов».")
    except Exception:
        logging.warning("Трансферное окно: игрок не запускал бота, предложение не доставлено")


@dp.callback_query(F.data == "tw_admin")
async def tw_admin(call: CallbackQuery, bot: Bot):
    if bot.id != TW_BOT_ID:
        return await call.answer()
    await call.answer()
    clubs = TW_DB["clubs"]
    lines = [f"• {c['name']} — {tw_money_str(c.get('balance'))}, {c.get('stars', 0)} звёзд" for c in clubs.values()]
    await call.message.answer(
        "🛠 Меню владельца (команды в личке):\n"
        "/twkeys — создать 10 ключей для владельцев клубов\n"
        "/twmoney Клуб 50 — добавить 50M виртуальных денег клубу\n"
        "/twtake Клуб 50 — снять 50M у клуба\n"
        "/twdelclub Клуб — удалить клуб\n"
        "/twlist — список клубов\n\n" + ("Клубы:\n" + "\n".join(lines) if lines else "Клубов пока нет."))


@dp.message(F.chat.type == "private", F.sticker)
async def sticker_id(message: Message, bot: Bot):
    if CONFIGS[bot.id].get("sticker_helper"):
        await message.answer(
            f"file_id стикера:\n<code>{message.sticker.file_id}</code>", parse_mode="HTML"
        )


@dp.message(F.chat.type == "private", F.text, ~F.text.startswith("/mystic"))
async def fallback(message: Message, bot: Bot):
    """Любой текст в личке вне заявки (например, после перезапуска бота): не молчим, показываем меню."""
    await message.answer(
        "Выберите нужную кнопку в меню и заполните шаблон. Если меню пропало, отправьте /start.",
        reply_markup=main_menu(bot.id),
    )


# ---------- Цветные кнопки (Bot API 9.4+) для ботов с "colored_buttons": True ----------
RED_CB = ("back", "preview_edit", "sng_cancel", "panel_close", "sng_edit", "skip_media")
GREEN_CB_PREFIX = ("acc:", "preview_send", "pos_done", "check_subs", "sng_publish", "panel_open", "sign:y", "inv:y", "bc:y")


def button_style(callback_data: str) -> str:
    if callback_data in RED_CB or callback_data.startswith(("rej:", "sign:n", "inv:n", "bc:n")):
        return "danger"
    if callback_data.startswith(GREEN_CB_PREFIX):
        return "success"
    return "primary"


class ColorButtonsMiddleware(BaseRequestMiddleware):
    """Красит inline-кнопки перед отправкой запроса. Если версия aiogram/Telegram не поддерживает — кнопки просто без цвета."""

    async def __call__(self, make_request, bot, method):
        markup = getattr(method, "reply_markup", None)
        if isinstance(markup, InlineKeyboardMarkup):
            try:
                for row in markup.inline_keyboard:
                    for btn in row:
                        if btn.callback_data and not getattr(btn, "style", None):
                            btn.style = button_style(btn.callback_data)
            except Exception:
                logging.debug("не удалось покрасить кнопки", exc_info=True)
        return await make_request(bot, method)


# ===================== БОТ ЛИГИ (TFTM) =====================
LEAGUE_IMG_OTPIS = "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"
LEAGUE_IMG_TP = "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"
LEAGUE_FM_IMG = {"otpis": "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",
                 "tp": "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",
                 "raspis": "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"}
LEAGUE_SRC = r'''"""Бот лиги (TFTM): отписи под постами канала, перенос времени, сводка расписания.

Запускается из tmm_bot.py той же командой, отдельным диспетчером (меню TM-ботов ему не мешает).
Если этого файла нет рядом с tmm_bot.py — остальные боты работают как раньше.
"""
import asyncio
import base64
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone

from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (BufferedInputFile, CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
                           Message, MessageEntity)

# ===================== НАСТРОЙКИ =====================
TOKEN = "9063437324:AAFTyo9gzNDQmjcZERho28bSNtH9GnrCNCg"
LEAGUE_TAG = "ЛК"                      # подпись в заголовке расписания
CHANNEL_USERNAME = "tftm5vs5"          # канал, где лежат посты лиги (старый канал TFTM)
ADMIN_CHAT = -1004299373882            # группа админов лиги: подтверждения и команды
OWNERS = [8013705246]                  # владельцы: могут всё
ANON_ADMIN_ID = 1087968824             # «анонимный админ» группы (его считаем админом)

# ИИ (Kilo gateway, формат OpenAI). Ключ лучше хранить в переменной окружения LEAGUE_AI_KEY.
AI_KEY = os.environ.get("LEAGUE_AI_KEY") or "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJlbnYiOiJwcm9kdWN0aW9uIiwia2lsb1VzZXJJZCI6IjFlMjZhNzY3LTVhNTItNDdmYy05MmQ3LTQyMWM0OWE0NDlhNCIsImFwaVRva2VuUGVwcGVyIjpudWxsLCJ2ZXJzaW9uIjozLCJpYXQiOjE3OTUyODUxODksImV4cCI6MTk1Mjk2NTE4OX0.C3LE2EaATOcHIk_7xPX2P2JjeW405NbZt9T9odkloos"
AI_MODEL = os.environ.get("LEAGUE_AI_MODEL") or "nvidia/nemotron-3.5-super-vl:free"
AI_URL = "https://ai-gateway.kilo.ai/api/v1/chat/completions"
OTPIS_OPEN_MIN = 40                    # за сколько минут до матча бот выкладывает пост отписи
TP_BEFORE_MIN = 20                     # за сколько минут до матча отпись закрывается (проверка/ТП)
MATCH_STEP_MIN = 60                    # шаг между матчами тура (13:00, 14:00, ...)
TP_SCORE = "3:0"                       # счёт тех. поражения
MSK = timezone(timedelta(hours=3))
# Картинки (base64 JPEG) подставляет tmm_bot.py; если пусто — посты уходят текстом
IMG_OTPIS_B64 = ""
IMG_TP_B64 = ""
IMG_RASPIS_B64 = ""
AI_MIN_CONF = 0.8                      # ниже этого ИИ ничего не решает сам
# =====================================================

DATA_FILE = "/data/league.json" if os.path.isdir("/data") else "league.json"
KEEP_POSTS = 300
OK, NO = "✅", "❌"

dp = Dispatcher()
SHARED = False   # True: бот общий с TM-ботом, чужие апдейты пропускаем дальше
_state = None
_admin_cache: dict = {}


# ---------- хранилище ----------
def _load() -> dict:
    global _state
    if _state is None:
        try:
            with open(DATA_FILE, encoding="utf-8") as f:
                _state = json.load(f)
        except Exception:
            _state = {}
        for k, v in (("posts", {}), ("threads", {}), ("reps", {}), ("pending", {}), ("seq", 0), ("users", {}), ("rep_by_name", {})):
            _state.setdefault(k, v)
    return _state


def _save():
    st = _load()
    for key in ("posts", "threads"):
        d = st[key]
        if len(d) > KEEP_POSTS:
            for k in sorted(d, key=int)[:len(d) - KEEP_POSTS]:
                d.pop(k, None)
    tmp = DATA_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False)
    os.replace(tmp, DATA_FILE)


# ---------- разбор текста ----------
def norm(s: str) -> str:
    """Название команды для сравнения: нижний регистр, только буквы/цифры."""
    s = s.casefold().replace("ё", "е")
    return re.sub(r"[^\w]+", " ", s).strip()


_TEAM_RE = re.compile(r"([^✅❌\n]+?)\s*(✅|❌)")
_SEP_RE = re.compile(r"\s[—–-]\s|:\s")


_JUNK_RE = re.compile("[\\[\\]🆚•\U0001F1E6-\U0001F1FF]")


def _clean_name(raw: str) -> str:
    return _JUNK_RE.sub("", _SEP_RE.split(raw)[-1]).strip(" -—–:•·.,")


def parse_marks(text: str) -> list:
    """Из поста с отписью достаёт [(название, '✅'|'❌')].
    Понимает «Лилль ❌», «Лилль - ✅», «Лилль ✅ Марсель ❌», «Отпись на матч А и Б — А ✅ Б ✅»."""
    res = []
    for line in (text or "").split("\n"):
        for m in _TEAM_RE.finditer(line):
            name = _clean_name(m.group(1))
            if name:
                res.append((name, m.group(2)))
    return res


_MATCH_RE = re.compile(r"^(.*?\S)\s+[-–—]\s+(\S.*?)\s*\((\d{1,2})[:.](\d{2})\)", re.M)


def parse_matches(text: str) -> list:
    """[(команда1, команда2, 'HH:MM')] из строк вида «Анже - Монако (15:00)»."""
    res = []
    for m in _MATCH_RE.finditer(text or ""):
        a = re.sub(r"^(?:\d+\s*[.)]\s*)?[^\w]*", "", m.group(1)).strip()
        res.append((a, m.group(2).strip(), f"{int(m.group(3)):02d}:{m.group(4)}"))
    return res


def mark_done(text: str, team: str) -> str:
    """Меняет ❌ на ✅ у одной команды (длина текста не меняется — форматирование не съезжает)."""
    out, pos, done = [], 0, False
    for m in _TEAM_RE.finditer(text):
        if not done and m.group(2) == NO and norm(_clean_name(m.group(1))) == norm(team):
            out.append(text[pos:m.start(2)] + OK)
            pos = m.end(2)
            done = True
    out.append(text[pos:])
    return "".join(out)


def find_teams_in_comment(comment: str, marks: list, alias: dict = None) -> list:
    """Какие из ещё не отписавшихся (❌) команд названы в комментарии (по имени или по алиасу, например клубу)."""
    c = " " + norm(comment) + " "
    found = []
    for name, mark in marks:
        n = norm(name)
        names = [n] + [k for k, v in (alias or {}).items() if norm(v) == n]
        if mark == NO and any(x and f" {x} " in c for x in names) and name not in found:
            found.append(name)
    return found


# ---------- ИИ ----------
_ai_last: dict = {}


def ai_enabled() -> bool:
    return bool(AI_KEY) and _load().get("ai", True)


async def ai_classify(comment: str, open_teams: list):
    """Спрашивает ИИ, что значит комментарий. Возвращает (team, action, conf) или None.
    team — строго одна из open_teams; ИИ ничего не меняет сам, только подсказывает."""
    import aiohttp
    prompt = (
        "Ты помощник футбольной лиги в Telegram. Под постом команды отписываются на матч.\n"
        f"Команды, которые ещё НЕ отписались: {json.dumps(open_teams, ensure_ascii=False)}\n"
        f"Комментарий: {json.dumps(comment, ensure_ascii=False)}\n"
        "Определи: комментарий — это отпись (команда подтверждает матч), отказ (команда не сможет/снимается) или другое "
        "(вопрос, болтовня, просьба о переносе).\n"
        'Ответь ТОЛЬКО JSON: {"team": "<точно одна из списка или null>", "action": "confirm|decline|other", "confidence": 0..1}. '
        "Если не уверен — action other."
    )
    body = {"model": AI_MODEL, "temperature": 0, "max_tokens": 300,
            "messages": [{"role": "user", "content": prompt}]}
    headers = {"Authorization": f"Bearer {AI_KEY}", "Content-Type": "application/json"}
    try:
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(timeout=timeout) as sess:
            async with sess.post(AI_URL, json=body, headers=headers) as r:
                data = await r.json(content_type=None)
        content = data["choices"][0]["message"]["content"] or ""
        mt = re.search(r"\{.*?\}", content, re.S)
        obj = json.loads(mt.group(0))
        team = obj.get("team")
        action = obj.get("action")
        conf = float(obj.get("confidence") or 0)
        if team not in open_teams or action not in ("confirm", "decline"):
            return None
        return team, action, conf
    except Exception:
        logging.warning("ИИ лиги не ответил/ответил не по формату", exc_info=True)
        return None


def ai_journal(entry: dict):
    st = _load()
    j = st.setdefault("ai_log", [])
    j.append(entry)
    del j[:-50]
    _save()


# ---------- права ----------
def is_owner(uid: int) -> bool:
    return uid in OWNERS


async def is_admin(bot: Bot, chat_id: int, uid: int) -> bool:
    if is_owner(uid) or uid == ANON_ADMIN_ID:
        return True
    key = (chat_id, uid)
    hit = _admin_cache.get(key)
    if hit and time.time() - hit[0] < 300:
        return hit[1]
    try:
        m = await bot.get_chat_member(chat_id, uid)
        ok = m.status in ("creator", "administrator")
    except Exception:
        ok = False
    _admin_cache[key] = (time.time(), ok)
    return ok


def is_league_channel(chat) -> bool:
    return (getattr(chat, "username", "") or "").lower() == CHANNEL_USERNAME.lower()


def ents_dump(ents) -> list:
    try:
        return [e.model_dump(exclude_none=True) for e in (ents or [])]
    except Exception:
        return []


def ents_load(raw) -> list:
    try:
        return [MessageEntity(**d) for d in (raw or [])]
    except Exception:
        return []


async def edit_post(bot: Bot, channel_id, post_id: int, text: str, is_caption: bool, ents: list):
    if is_caption:
        await bot.edit_message_caption(chat_id=channel_id, message_id=post_id,
                                       caption=text, caption_entities=ents_load(ents) or None)
    else:
        await bot.edit_message_text(chat_id=channel_id, message_id=post_id, text=text,
                                    entities=ents_load(ents) or None)


def who(m: Message) -> str:
    u = m.from_user
    if not u:
        return "?"
    return f"@{u.username}" if u.username else f"{u.full_name} ({u.id})"


# ---------- запоминаем посты канала ----------
def _remember_post(m: Message):
    st = _load()
    text = m.text or m.caption or ""
    st["channel_id"] = m.chat.id
    st["posts"][str(m.message_id)] = {
        "text": text, "caption": bool(m.caption and not m.text),
        "ents": ents_dump(m.entities or m.caption_entities), "date": int(m.date.timestamp()),
    }
    _save()


@dp.channel_post()
async def on_channel_post(m: Message, bot: Bot):
    if is_league_channel(m.chat):
        _remember_post(m)
        await channel_results(bot, m)


@dp.edited_channel_post()
async def on_channel_edit(m: Message):
    if is_league_channel(m.chat):
        _remember_post(m)


# ---------- команды админов ----------
async def _allowed(m: Message, bot: Bot) -> bool:
    if not m.from_user:
        return False
    if m.chat.type == "private":
        return is_owner(m.from_user.id)
    return m.chat.id == ADMIN_CHAT and await is_admin(bot, ADMIN_CHAT, m.from_user.id)


HELP = ("🏆 Бот лиги\n\n"
        "БЫСТРЫЙ СТАРТ: 1) /rep Клуб @юз — представители; 2) /tour ... — расписание; 3) дальше бот сам. Что-то не так? — /check\n\n"
        "АВТОМАТИКА\n"
        "• Под постом с отписью пишут название команды — бот меняет ❌ на ✅.\n"
        "• За 40 мин до матча бот сам выкладывает пост отписи и пишет представителям в лс; отпись закрывается за 20 мин: не отписалась одна — ей ТП 3:0; обе — ТП по рулетке.\n"
        "• Когда записаны все результаты раунда, бот сам выкладывает следующий тур.\n"
        "• За 10 мин до закрытия отписи — ещё одно напоминание в лс тем, кто не отписался.\n"
        "• Представитель пишет боту в лс «перенос 18:30» — сопернику уходят кнопки, при согласии бот меняет расписание и пишет в канал.\n\n"
        "КОМАНДЫ (в группе админов)\n"
        "/tour 22.11.26 13:00 | 1/8 - финала / 2 сетка\n(со следующих строк пары: «Команда / Команда») — выложить расписание и отписи\n"
        "/res Команда 2:1 Команда — записать результат\n"
        "/tp Команда — дать тех. поражение\n"
        "/perenos Команда 18:30 — перенос времени\n"
        "/raspis — состояние тура · /tourdel — сбросить тур\n"
        "/flag Команда 🇮🇹 — флаг в расписании\n"
        "/groups + список групп — режим как Копа Америка (4 группы по 4, таблицы, плей-офф)\n"
        "/past — внести уже сыгранные матчи групп (по строке «Бразилия 2:1 Аргентина»)\n"
        "/round 23.11.26 12:30 [C D] [шаг 60] — выложить следующий матчдень групп (шаг между матчами, по умолч. 40 мин) · /table — таблицы\n"
        "/setimg otpis|tp|raspis — ответом на фото/видео: шаблон для постов (видео тоже можно)\n"
        "/rep Клуб @юзернейм — представитель клуба (можно несколько @юз; или ответом на человека) · /unrep Клуб @юз · /reps\n"
        "/style fm|tftm — вид расписания · /nickflow on|off — после отписей спросить ник у хозяина матча (Вип)\n"
        "/confirm on|off — подтверждение отписей админами (выкл: принимаются сразу)\n"
        "/auto on|off — вкл/выкл автоматику · /ai on|off — ИИ для комментариев")


@dp.message(Command("start", "help"))
async def cmd_start(m: Message, bot: Bot, command: CommandObject):
    if SHARED:
        from aiogram.exceptions import SkipHandler
        if (command.command or "").lower() == "start" or not await _allowed(m, bot):
            raise SkipHandler()
    if await _allowed(m, bot):
        await m.answer(HELP)
    elif m.chat.type == "private":
        teams = _my_teams(m.from_user.id)
        if teams:
            await m.answer("🏆 Бот лиги. Ты представитель: " + ", ".join(teams) +
                           ".\nСюда придут напоминания об отписи. Попросить перенос матча: напиши «перенос 18:30».")
        else:
            await m.answer("Бот лиги. Работает в канале и группе админов.")


def _split_people(args: list):
    """Хвост команды: @юзы и ID → (остаток слов, [id], [юз])."""
    ids, names = [], []
    while args and (re.fullmatch(r"@\w{3,}", args[-1]) or re.fullmatch(r"-?\d{5,}", args[-1])):
        x = args.pop()
        (names if x.startswith("@") else ids).append(x.lstrip("@").lower() if x.startswith("@") else int(x))
    return args, ids, names


@dp.message(Command("rep"))
async def cmd_rep(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    args, ids, names = _split_people((command.args or "").split())
    if not ids and not names and m.reply_to_message and m.reply_to_message.from_user:
        ids.append(m.reply_to_message.from_user.id)
    team = norm(" ".join(args))
    if not team or not (ids or names):
        await m.answer("Формат: /rep Клуб @юзернейм (можно несколько) — или ответом на сообщение человека")
        return
    st = _load()
    lst = st["reps"].setdefault(team, [])
    out = []
    for name in names:
        uid = st["users"].get(name)
        if not uid:
            try:
                uid = (await bot.get_chat("@" + name)).id
            except Exception:
                uid = None
        if uid:
            ids.append(uid)
        else:
            pend = st["rep_by_name"].setdefault(team, [])
            if name not in pend:
                pend.append(name)
            out.append(f"⏳ @{name} привяжется сам, как только напишет боту (/start) или комментарий под постом")
    for uid in ids:
        if uid not in lst:
            lst.append(uid)
        out.append(f"✅ {uid} — представитель «{team}»")
    _save()
    await m.answer("\n".join(out))


@dp.message(Command("unrep"))
async def cmd_unrep(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    args, ids, names = _split_people((command.args or "").split())
    team = norm(" ".join(args))
    st = _load()
    for name in names:
        if st["users"].get(name):
            ids.append(st["users"][name])
        if name in st["rep_by_name"].get(team, []):
            st["rep_by_name"][team].remove(name)
    removed = 0
    for uid in ids:
        if uid in st["reps"].get(team, []):
            st["reps"][team].remove(uid)
            removed += 1
    _save()
    await m.answer("Убрал" if removed or names else "Такого нет. Формат: /unrep Клуб @юзернейм")


@dp.message(Command("reps"))
async def cmd_reps(m: Message, bot: Bot):
    if not await _allowed(m, bot):
        return
    st = _load()
    inv = {v: k for k, v in st["users"].items()}
    lines = []
    for t, u in sorted(st["reps"].items()):
        if u:
            lines.append(f"{t}: " + ", ".join(("@" + inv[i]) if i in inv else str(i) for i in u))
    for t, names in sorted(st["rep_by_name"].items()):
        if names:
            lines.append(f"{t} (ждём): " + ", ".join("@" + n for n in names))
    await m.answer("\n".join(lines) or "Список пуст")


class _Remember(BaseMiddleware):
    """Запоминает @юзернейм → ID у всех, кто пишет боту, и привязывает ждущих представителей."""
    async def __call__(self, handler, event, data):
        try:
            u = getattr(event, "from_user", None)
            if u and not u.is_bot and u.username:
                st = _load()
                low = u.username.lower()
                changed = st["users"].get(low) != u.id
                st["users"][low] = u.id
                for team, names in list(st["rep_by_name"].items()):
                    if low in names:
                        names.remove(low)
                        if u.id not in st["reps"].setdefault(team, []):
                            st["reps"][team].append(u.id)
                        changed = True
                        try:
                            await data["bot"].send_message(ADMIN_CHAT, f"✅ @{low} привязан к клубу «{team}» как представитель")
                        except Exception:
                            pass
                if changed:
                    _save()
        except Exception:
            logging.exception("не удалось запомнить пользователя")
        return await handler(event, data)


dp.message.outer_middleware(_Remember())


@dp.message(Command("ai"))
async def cmd_ai(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower()
    st = _load()
    if arg in ("on", "off"):
        st["ai"] = arg == "on"
        _save()
    log = st.get("ai_log", [])[-5:]
    lines = [f"🤖 ИИ: {'включён' if ai_enabled() else 'выключен'} (/ai on, /ai off)"]
    for e in log:
        lines.append(f"• {e['by']}: «{e['text'][:60]}» → {e['team']} / {e['action']} / {e['conf']}")
    await m.answer("\n".join(lines))


# ---------- тур, расписание, тех. поражения ----------
def _fmt_date(iso: str) -> str:
    y, mo, d = iso.split("-")
    return f"{d}.{mo}.{y[2:]}"


def _match_dt(tour: dict, m: dict) -> datetime:
    y, mo, d = map(int, tour["date"].split("-"))
    hh, mm = map(int, m["time"].split(":"))
    return datetime(y, mo, d, hh, mm, tzinfo=MSK)


def _flag(name: str) -> str:
    return _load().get("flags", {}).get(norm(name), "")


_GL = {"A": "🅰", "B": "🅱"}


def render_copa(tour: dict) -> str:
    out = [f"РАСПИСАНИЕ — {tour['title']}", ""]
    last = None
    for m in tour["matches"]:
        g = m.get("group")
        if g and g != last:
            if last is not None:
                out.append("")
            out += [f"ГРУППА {_GL.get(g, g)}"]
            last = g
        f1, f2 = _flag(m["a"]), _flag(m["b"])
        out.append(f"{(f1 + ' ') if f1 else ''}{m['a']} 🆚 {(f2 + ' ') if f2 else ''}{m['b']} ⌛{m['time']}")
    out.append("")
    return "\n".join(out).strip()


DEFAULT_FLAG = "🇪🇺"


def render_fm(tour: dict) -> str:
    out = ["📌〰️‼️ рассписание ‼️〰️📌", ""]
    for m in tour["matches"]:
        f1, f2 = _flag(m["a"]) or DEFAULT_FLAG, _flag(m["b"]) or DEFAULT_FLAG
        out += [f"[{f1}]{m['a']} • 🆚 • {m['b']}[{f2}]", f"⏰{m['time']}", ""]
    out += ["〰️〰️〰️〰️〰️〰️⬇️〰️〰️〰️〰️〰️", "", "📌важная информация", "", "🏟️Вип клубов с права", "",
            "🇷🇺время матчей идут по МСК", "", f"‼️на отписи {OTPIS_OPEN_MIN - TP_BEFORE_MIN} минут"]
    return "\n".join(out)


def render_schedule(tour: dict) -> str:
    if tour.get("style") == "copa":
        return render_copa(tour)
    if tour.get("style") == "fm":
        return render_fm(tour)
    out = [f"❗️РАСПИСАНИЕ {LEAGUE_TAG} НА {_fmt_date(tour['date'])}❗️", "", f"{tour['title']} |", ""]
    for m in tour["matches"]:
        f1, f2 = _flag(m["a"]), _flag(m["b"])
        left = f"[{f1}] " if f1 else ""
        right = f" [{f2}]" if f2 else ""
        hh, mm = m["time"].split(":")
        out.append(f"{left}{m['a']} / {m['b']}{right}")
        out.append(f"⏱️ (Время) - {hh} : {mm}")
        out.append(f"🏟️ (Вип) - {m['vip']}")
        out.append("")
    return "\n".join(out).strip()


def otpis_text(m: dict, style: str = "") -> str:
    if style == "fm":
        f1, f2 = _flag(m["a"]) or DEFAULT_FLAG, _flag(m["b"]) or DEFAULT_FLAG
        return (f"Отпись на матч\n\n[{f1}]{m['a']} • 🆚 • {m['b']}[{f2}]\n🔜{m['time']}\n🏟 Вип: {m['vip']}"
                f"\n\n{m['a']} {NO}\n{m['b']} {NO}")
    return f"Отпись на матч {m['a']} и {m['b']}\n\n{m['a']} {NO}\n{m['b']} {NO}"


def _store_sent(msg, text: str, caption: bool = False):
    st = _load()
    st["channel_id"] = msg.chat.id
    st["posts"][str(msg.message_id)] = {"text": text, "caption": caption, "ents": [], "date": int(time.time())}
    _save()


def _channel(st=None):
    return (st or _load()).get("channel_id") or f"@{CHANNEL_USERNAME}"


async def send_post(bot: Bot, text: str, kind: str = ""):
    """Пост в канал. kind: otpis / tp / raspis. Если для вида задан шаблон (/setimg) — шлём с ним
    (фото, видео или гифка + подпись), иначе встроенную картинку, иначе просто текст."""
    media = _load().get("media", {}).get(kind) if kind else None
    builtin = {"otpis": IMG_OTPIS_B64, "tp": IMG_TP_B64, "raspis": IMG_RASPIS_B64}.get(kind, "")
    if len(text) <= 1000 and (media or builtin):
        try:
            if media:
                send = getattr(bot, {"photo": "send_photo", "video": "send_video",
                                     "animation": "send_animation"}.get(media["type"], "send_photo"))
                msg = await send(_channel(), media["id"], caption=text)
            else:
                msg = await bot.send_photo(_channel(), BufferedInputFile(base64.b64decode(builtin), "post.jpg"),
                                           caption=text)
            _store_sent(msg, text, True)
            return msg
        except Exception:
            logging.exception("не удалось отправить пост с медиа, шлю текстом")
    msg = await bot.send_message(_channel(), text)
    _store_sent(msg, text)
    return msg


async def publish_tour(bot: Bot, date_iso: str, start: str, title: str, pairs: list,
                       style: str = "", step: int = 0, groups: list = None, kind: str = ""):
    """Выкладывает расписание и посты с отписями, запоминает тур."""
    st = _load()
    hh, mm = map(int, start.split(":"))
    base = datetime(2000, 1, 1, hh, mm)
    now = datetime.now(MSK)
    step = step or (40 if style == "copa" else (30 if style == "fm" else MATCH_STEP_MIN))
    tour = {"date": date_iso, "start": start, "title": title, "matches": [], "advanced": False,
            "style": style, "kind": kind}
    for i, (a, b) in enumerate(pairs):
        t = (base + timedelta(minutes=step * i)).strftime("%H:%M")
        tour["matches"].append({"a": a, "b": b, "time": t, "vip": (b if style == "fm" else a), "post": None,
                                "checked": False, "res": None, "group": (groups[i] if groups else None)})
    for m in tour["matches"]:
        m["armed"] = now < _match_dt(tour, m) - timedelta(minutes=TP_BEFORE_MIN)
    text = render_schedule(tour)
    msg = await send_post(bot, text, "raspis")
    tour["sched_post"] = msg.message_id
    tour["sched_caption"] = bool(st["posts"][str(msg.message_id)]["caption"])
    st["tour"] = tour
    _save()
    return tour


def _find_match(tour: dict, name: str):
    n = norm(name)
    for m in tour["matches"]:
        if n in (norm(m["a"]), norm(m["b"])):
            return m
    return None


async def record_result(bot: Bot, tour: dict, m: dict, winner, score: str, tp: bool, sa=None, sb=None):
    if sa is None and winner:
        sa, sb = (3, 0) if norm(winner) == norm(m["a"]) else (0, 3)
    m["res"] = {"w": winner, "score": score, "tp": tp, "sa": sa, "sb": sb}
    if m.get("group") and sa is not None:
        _load().setdefault("gm", {})[_pair_key(m["group"], m["a"], m["b"])] = {"g": m["group"], "a": m["a"], "b": m["b"],
                                                                         "sa": sa, "sb": sb}
    _save()
    await maybe_advance(bot)


async def give_tp(bot: Bot, tour: dict, m: dict, loser: str, reason: str):
    winner = m["b"] if norm(loser) == norm(m["a"]) else m["a"]
    text = (f"⚠️ ТЕХНИЧЕСКОЕ ПОРАЖЕНИЕ\n\n{m['a']} / {m['b']}\n\n"
            f"ТП клуб {loser} — {reason}\nСчёт: {TP_SCORE} в пользу {winner}")
    await send_post(bot, text, "tp")
    await record_result(bot, tour, m, winner, TP_SCORE, True)


def _next_title(title: str) -> str:
    mt = re.search(r"1/(\d+)", title)
    if not mt:
        return title
    n = int(mt.group(1))
    if n <= 2:
        return re.sub(r"1/2(\s*-?\s*финала)?", "Финал", title, count=1, flags=re.I)
    return title.replace(mt.group(0), f"1/{n // 2}", 1)


# ---------- групповой этап (как Копа Америка) ----------
_RR = [[(0, 1), (2, 3)], [(0, 2), (1, 3)], [(0, 3), (1, 2)]]


def _pair_key(g: str, a: str, b: str) -> str:
    return g + "|" + "|".join(sorted([norm(a), norm(b)]))


def _nation(name: str):
    """Название страны по названию страны или клуба: (группа, страна) или None."""
    st = _load()
    n = norm(name)
    n = norm(st.get("alias", {}).get(n, name))
    for g, teams in st.get("groups", {}).items():
        for t in teams:
            if norm(t["n"]) == n:
                return g, t["n"]
    return None


def standings(g: str) -> list:
    st = _load()
    tab = {t["n"]: [0, 0, 0, 0] for t in st["groups"][g]}      # очки, игры, забито, пропущено
    for v in st.get("gm", {}).values():
        if v["g"] != g:
            continue
        for me, f, a in ((v["a"], v["sa"], v["sb"]), (v["b"], v["sb"], v["sa"])):
            if me in tab:
                tab[me][0] += 3 if f > a else (1 if f == a else 0)
                tab[me][1] += 1
                tab[me][2] += f
                tab[me][3] += a
    return sorted(tab.items(), key=lambda kv: (-kv[1][0], -(kv[1][2] - kv[1][3]), -kv[1][2], kv[0]))


def table_text(g: str) -> str:
    out = [f"📊 ТАБЛИЦА · ГРУППА {_GL.get(g, g)}", ""]
    for i, (n, (p, gp, gf, ga)) in enumerate(standings(g), 1):
        fl = _flag(n)
        out.append(f"{i}. {(fl + ' ') if fl else ''}{n} — {p} очк. · {gp} игр · {gf}:{ga}")
    return "\n".join(out)


def _next_groups(st) -> list:
    """Какие группы играют следующий матчдень: по две с наименьшим числом сыгранных туров."""
    gr = st.get("g_round", {})
    left = [g for g in sorted(st["groups"]) if gr.get(g, 0) < 3]
    if not left:
        return []
    lo = min(gr.get(g, 0) for g in left)
    return [g for g in left if gr.get(g, 0) == lo][:2]


async def start_matchday(bot: Bot, date_iso: str, start: str, only: list = None, step: int = 0):
    st = _load()
    gl = only or _next_groups(st)
    if not gl:
        return None
    rnd = st.get("g_round", {}).get(gl[0], 0) + 1
    pairs, gs = [], []
    for g in gl:
        teams = [t["n"] for t in st["groups"][g]]
        for i, j in _RR[rnd - 1]:
            pairs.append((teams[i], teams[j]))
            gs.append(g)
    return await publish_tour(bot, date_iso, start, f"{rnd} ТУР", pairs, style="copa", step=step, groups=gs, kind="groups")


def _tomorrow(date_iso: str) -> str:
    y, mo, d = map(int, date_iso.split("-"))
    return (datetime(y, mo, d) + timedelta(days=1)).strftime("%Y-%m-%d")


async def advance_groups(bot: Bot, tour: dict):
    st = _load()
    gl = []
    for m in tour["matches"]:
        if m["group"] not in gl:
            gl.append(m["group"])
    gr = st.setdefault("g_round", {})
    for g in gl:
        gr[g] = gr.get(g, 0) + 1
    _save()
    for g in gl:
        await send_post(bot, table_text(g))
    if not st.get("auto", True):
        await bot.send_message(ADMIN_CHAT, "✅ Матчдень закончен. Следующий: /round 23.11.26 15:00")
        return
    nd = _tomorrow(tour["date"])
    nt = await start_matchday(bot, nd, tour["start"])
    if nt:
        await bot.send_message(ADMIN_CHAT, f"🤖 Матчдень закончен, таблицы в канале. Выложил {nt['title']} на {_fmt_date(nd)}.")
        return
    gs = sorted(st["groups"])
    if len(gs) % 2:
        await bot.send_message(ADMIN_CHAT, "✅ Группы закончены. Число групп нечётное — плей-офф оформи сам: /tour")
        return
    top = {g: [n for n, _ in standings(g)[:2]] for g in gs}
    pairs = []
    for i in range(0, len(gs), 2):
        a, b = gs[i], gs[i + 1]
        pairs += [(top[a][0], top[b][1]), (top[b][0], top[a][1])]
    n = len(pairs)
    title = {1: "ФИНАЛА", 2: "1/2 ФИНАЛА", 4: "1/4 ФИНАЛА", 8: "1/8 ФИНАЛА"}.get(n, f"1/{n} ФИНАЛА")
    await publish_tour(bot, nd, tour["start"], title, pairs, style="copa", kind="")
    await bot.send_message(ADMIN_CHAT, f"🤖 Группы закончены. Плей-офф ({title}) выложен на {_fmt_date(nd)}: " +
                           "; ".join(f"{a} — {b}" for a, b in pairs))


def _parse_groups(text: str):
    groups, cur, flags, alias = {}, None, {}, {}
    for raw in text.split("\n"):
        ln = raw.strip().replace("\ufe0f", "")
        if not ln:
            continue
        h = re.match(r"(?i)^групп[аы]\s+(\S+)", ln)
        if h:
            tok = h.group(1)
            cur = "A" if tok == "🅰" else ("B" if tok == "🅱" else tok.upper()[:1])
            groups[cur] = []
            continue
        mt = re.match(r"^([\U0001F1E6-\U0001F1FF]{2})?\s*(.+?)\s+[—–-]\s+(.+)$", ln)
        if mt and cur:
            nation, club = mt.group(2).strip(), mt.group(3).strip()
            groups[cur].append({"n": nation, "club": club})
            if mt.group(1):
                flags[norm(nation)] = mt.group(1)
            alias[norm(club)] = nation
    return groups, flags, alias


@dp.message(Command("groups"))
async def cmd_groups(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    groups, flags, alias = _parse_groups(command.args or "")
    if not groups or any(len(v) != 4 for v in groups.values()):
        await m.answer("Не разобрал. Нужно по 4 команды в группе:\n/groups\nГРУППА 🅰\n🇧🇷 Бразилия — пфл псж\n"
                       "🇦🇷 Аргентина — Челси\n…")
        return
    st = _load()
    st["groups"], st["g_round"], st["gm"] = groups, {}, {}
    st.setdefault("flags", {}).update(flags)
    st["alias"] = alias
    _save()
    await m.answer("✅ Группы сохранены: " + ", ".join(f"{g} ({len(v)})" for g, v in groups.items()) +
                   "\nЗапуск: /round 23.11.26 15:00 — бот выложит 1 тур групп А и B, дальше сам.\n"
                   "В комментариях можно писать и страну, и клуб.")


@dp.message(Command("past"))
async def cmd_past(m: Message, command: CommandObject, bot: Bot):
    """Уже сыгранные матчи групп: по одному в строке «Бразилия 2:1 Аргентина»."""
    if not await _allowed(m, bot):
        return
    st = _load()
    if not st.get("groups"):
        await m.answer("Сначала /groups")
        return
    ok, bad = 0, []
    for ln in (command.args or "").split("\n"):
        mt = re.match(r"^\s*(.+?)\s+(\d+)\s*[:\-]\s*(\d+)\s+(.+?)\s*$", ln)
        if not mt:
            if ln.strip():
                bad.append(ln.strip())
            continue
        x, y = _nation(mt.group(1)), _nation(mt.group(4))
        if not x or not y or x[0] != y[0] or x[1] == y[1]:
            bad.append(ln.strip())
            continue
        st.setdefault("gm", {})[_pair_key(x[0], x[1], y[1])] = {"g": x[0], "a": x[1], "b": y[1],
                                                                "sa": int(mt.group(2)), "sb": int(mt.group(3))}
        ok += 1
    # сколько туров сыграно в группе = матчей в группе / 2
    cnt = {}
    for v in st.get("gm", {}).values():
        cnt[v["g"]] = cnt.get(v["g"], 0) + 1
    st["g_round"] = {g: min(3, cnt.get(g, 0) // 2) for g in st["groups"]}
    _save()
    txt = f"✅ Записал матчей: {ok}. Сыграно туров по группам: " + ", ".join(f"{g}={n}" for g, n in sorted(st["g_round"].items()))
    if bad:
        txt += "\n⚠️ Не понял: " + "; ".join(bad)
    txt += "\n\n" + "\n\n".join(table_text(g) for g in sorted(st["groups"]))
    txt += "\n\nДальше: /round 23.11.26 15:00 — выложить следующий тур."
    await m.answer(txt)


@dp.message(Command("round"))
async def cmd_round(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    args = command.args or ""
    sm = re.search(r"\s+(?:шаг|step)\s+(\d+)", args, re.I)
    step = int(sm.group(1)) if sm else 0
    args = re.sub(r"\s+(?:шаг|step)\s+\d+", "", args, flags=re.I)
    mt = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})\s+(\d{1,2})[:.](\d{2})(?:\s+([A-Za-zА-Яа-я](?:\s+[A-Za-zА-Яа-я])*))?\s*$",
                  args)
    st = _load()
    if not mt or not st.get("groups"):
        await m.answer("Формат: /round 23.11.26 15:00 (после /groups). Можно указать группы: /round 23.11.26 15:00 C D")
        return
    tour = st.get("tour")
    if tour and not tour.get("advanced") and any(not x["res"] for x in tour["matches"]):
        await m.answer("Предыдущий матчдень не закончен (/raspis). Запиши результаты или /tourdel.")
        return
    d, mo, y = int(mt.group(1)), int(mt.group(2)), int(mt.group(3))
    y += 2000 if y < 100 else 0
    only = [x.upper() for x in mt.group(6).split()] if mt.group(6) else None
    try:
        date_iso = datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        await m.answer("Дата неверная")
        return
    nt = await start_matchday(bot, date_iso, f"{int(mt.group(4)):02d}:{mt.group(5)}", only, step)
    await m.answer("✅ Выложил " + nt["title"] if nt else "Все туры групп уже сыграны")


@dp.message(Command("table"))
async def cmd_table(m: Message, bot: Bot):
    if not await _allowed(m, bot):
        return
    st = _load()
    if not st.get("groups"):
        await m.answer("Групп нет. /groups")
        return
    await m.answer("\n\n".join(table_text(g) for g in sorted(st["groups"])))


async def maybe_advance(bot: Bot):
    st = _load()
    tour = st.get("tour")
    if not tour or tour.get("advanced") or any(not m["res"] for m in tour["matches"]):
        return
    tour["advanced"] = True
    _save()
    if tour.get("kind") == "groups":
        await advance_groups(bot, tour)
        return
    winners = [m["res"]["w"] for m in tour["matches"]]
    if len(winners) == 1:
        await bot.send_message(_channel(), f"🏆 Победитель: {winners[0]}")
        await bot.send_message(ADMIN_CHAT, f"🏆 Турнир завершён, победитель: {winners[0]}")
        return
    if len(winners) % 2:
        await bot.send_message(ADMIN_CHAT, f"✅ Раунд закончен. Победители: {', '.join(winners)}. "
                                           "Нечётное число — следующий тур сделай сам: /tour")
        return
    pairs = [(winners[i], winners[i + 1]) for i in range(0, len(winners), 2)]
    y, mo, d = map(int, tour["date"].split("-"))
    nxt = (datetime(y, mo, d) + timedelta(days=1)).strftime("%Y-%m-%d")
    title = _next_title(tour["title"])
    if not st.get("auto", True):
        await bot.send_message(ADMIN_CHAT, "✅ Раунд закончен, авто выключено. Следующий тур:\n" +
                               "\n".join(f"{a} / {b}" for a, b in pairs))
        return
    nt = await publish_tour(bot, nxt, tour["start"], title, pairs, style=tour.get("style", ""))
    await bot.send_message(ADMIN_CHAT, f"🤖 Раунд закончен — выложил следующий тур ({_fmt_date(nxt)}, {title}). "
                                       "Дата/время не те? /tour перевыложит, /perenos поменяет время.")


def _status_of(post_id) -> dict:
    p = _load()["posts"].get(str(post_id))
    return {norm(n): mk == OK for n, mk in parse_marks(p["text"])} if p else {}


async def open_otpis(bot: Bot, m: dict):
    """Выкладывает пост отписи на матч и пишет представителям в лс."""
    st = _load()
    pm = await send_post(bot, otpis_text(m, st["tour"].get("style", "")), "otpis")
    m["post"] = pm.message_id
    m["open_sent"] = True
    _save()
    dt = _match_dt(st["tour"], m) - timedelta(minutes=TP_BEFORE_MIN)
    for team in (m["a"], m["b"]):
        for uid in st["reps"].get(norm(team), []):
            try:
                await bot.send_message(uid, f"📝 Открыта отпись на матч {m['a']} / {m['b']} ({m['time']} МСК). "
                                            f"Отпишись под постом в канале до {dt.strftime('%H:%M')}, иначе будет ТП.")
            except Exception:
                pass


async def check_deadlines(bot: Bot):
    st = _load()
    tour = st.get("tour")
    if not tour or not st.get("auto", True):
        return
    now = datetime.now(MSK)
    for m in tour["matches"]:
        if m["res"] or m["checked"]:
            continue
        dt = _match_dt(tour, m)
        # 1) за OTPIS_OPEN_MIN минут — открываем отпись
        if not m.get("open_sent") and not m.get("post"):
            if now < dt - timedelta(minutes=OTPIS_OPEN_MIN):
                continue
            await open_otpis(bot, m)
        # 2) за 10 минут до закрытия — напоминание тем, кто ещё не отписался
        if m.get("armed") and not m.get("reminded") and now >= dt - timedelta(minutes=TP_BEFORE_MIN + 10) and now < dt:
            m["reminded"] = True
            _save()
            s0 = _status_of(m["post"])
            for team in (m["a"], m["b"]):
                if not s0.get(norm(team)):
                    for uid in st["reps"].get(norm(team), []):
                        try:
                            await bot.send_message(uid, f"⏰ {team}: осталось 10 минут, чтобы отписаться на матч "
                                                        f"{m['a']} / {m['b']} ({m['time']} МСК).")
                        except Exception:
                            pass
        # 3) отпись закрылась — ТП
        if now < dt - timedelta(minutes=TP_BEFORE_MIN):
            continue
        m["checked"] = True
        _save()
        if not m.get("armed") or now >= dt:
            await bot.send_message(ADMIN_CHAT, f"⚠️ {m['a']} / {m['b']} ({m['time']}): отписи не успели пройти "
                                               "до дедлайна — решайте вручную (/tp Команда или /res).")
            continue
        s = _status_of(m["post"])
        da, db = s.get(norm(m["a"]), False), s.get(norm(m["b"]), False)
        if da and db:
            await bot.send_message(ADMIN_CHAT, f"✅ {m['a']} / {m['b']} ({m['time']}): обе команды отписались")
        elif da or db:
            loser = m["b"] if da else m["a"]
            await give_tp(bot, tour, m, loser, "не отписался(лась) вовремя")
        else:
            loser = random.choice([m["a"], m["b"]])
            await give_tp(bot, tour, m, loser, "никто не отписался, решено по рулетке 🎰")


async def scheduler(bot: Bot):
    while True:
        try:
            await check_deadlines(bot)
        except Exception:
            logging.exception("ошибка проверки дедлайнов лиги")
        await asyncio.sleep(30)


@dp.message(Command("tour"))
async def cmd_tour(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    lines = [x.strip() for x in (command.args or "").split("\n") if x.strip()]
    head = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})\s+(\d{1,2})[:.](\d{2})\s*(?:\|\s*(.*))?$", lines[0]) if lines else None
    pairs = []
    for ln in lines[1:]:
        p = re.split(r"\s+(?:/|-|—|–|vs)\s+", ln, maxsplit=1)
        if len(p) == 2 and p[0] and p[1]:
            pairs.append((p[0].strip(), p[1].strip()))
    if not head or not pairs:
        await m.answer("Формат:\n/tour 22.11.26 13:00 | 1/8 - финала / 2 сетка\nФлай акулки / Комо\nАстрахолл / Ривалс\n…")
        return
    d, mo, y = int(head.group(1)), int(head.group(2)), int(head.group(3))
    y += 2000 if y < 100 else 0
    try:
        date_iso = datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        await m.answer("Дата неверная")
        return
    start = f"{int(head.group(4)):02d}:{head.group(5)}"
    tour = await publish_tour(bot, date_iso, start, (head.group(6) or "Расписание").strip(), pairs,
                              style=_load().get("style", ""))
    await m.answer(f"✅ Выложил расписание ({len(pairs)} матч.). "
                   f"Пост отписи бот выложит за {OTPIS_OPEN_MIN} мин до каждого матча, отпись закроется за {TP_BEFORE_MIN} мин.")


@dp.message(Command("tourdel"))
async def cmd_tourdel(m: Message, bot: Bot):
    if await _allowed(m, bot):
        _load().pop("tour", None)
        _save()
        await m.answer("Текущий тур сброшен (посты в канале остались)")


@dp.message(Command("res"))
async def cmd_res(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    mt = re.match(r"^(.+?)\s+(\d+)\s*[:\-]\s*(\d+)\s+(.+)$", command.args or "")
    tour = _load().get("tour")
    if not mt or not tour:
        await m.answer("Формат: /res Флай акулки 2:1 Комо (нужен активный тур)")
        return
    n1, s1, s2, n2 = mt.group(1), int(mt.group(2)), int(mt.group(3)), mt.group(4)
    mm = _find_match(tour, n1)
    if not mm or {norm(n1), norm(n2)} != {norm(mm["a"]), norm(mm["b"])}:
        await m.answer("Не нашёл такой матч в текущем туре")
        return
    sa, sb = (s1, s2) if norm(n1) == norm(mm["a"]) else (s2, s1)
    if sa == sb and not mm.get("group"):
        await m.answer("Ничья в плей-офф — укажи итоговый счёт")
        return
    winner = None if sa == sb else (mm["a"] if sa > sb else mm["b"])
    await record_result(bot, tour, mm, winner, f"{sa}:{sb}", False, sa, sb)
    await m.answer(f"✅ Записал: {mm['a']} {sa}:{sb} {mm['b']}" + (f" — победа {winner}" if winner else " — ничья"))


@dp.message(Command("tp"))
async def cmd_tp(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    tour = _load().get("tour")
    mm = _find_match(tour, command.args or "") if tour else None
    if not mm:
        await m.answer("Формат: /tp Команда (кому дать тех. поражение)")
        return
    loser = mm["a"] if norm(mm["a"]) == norm(command.args) else mm["b"]
    await give_tp(bot, tour, mm, loser, "решение админов")


async def _set_media(m: Message, bot: Bot, kind: str, src: Message):
    st = _load()
    if kind not in ("otpis", "tp", "raspis"):
        await m.answer("Вид: otpis (отпись), tp (тех. поражение), raspis (расписание)")
        return
    if src.photo:
        item = {"type": "photo", "id": src.photo[-1].file_id}
    elif src.video:
        item = {"type": "video", "id": src.video.file_id}
    elif src.animation:
        item = {"type": "animation", "id": src.animation.file_id}
    else:
        await m.answer("Ответь этой командой на фото или видео")
        return
    st.setdefault("media", {})[kind] = item
    _save()
    await m.answer(f"✅ Шаблон «{kind}» сохранён ({item['type']}). Дальше посты этого вида идут с ним.")


@dp.message(Command("setimg"))
async def cmd_setimg(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower().split()
    if len(arg) == 2 and arg[1] == "off":
        _load().get("media", {}).pop(arg[0], None)
        _save()
        await m.answer("Шаблон убран, будет встроенный/текст")
        return
    if not arg:
        await m.answer("Ответь на фото/видео: /setimg otpis | tp | raspis\n/setimg raspis off — убрать")
        return
    await _set_media(m, bot, arg[0], m.reply_to_message or m)


@dp.message(F.caption.regexp(r"^/setimg(@\w+)?\s+\w+"))
async def cmd_setimg_caption(m: Message, bot: Bot):
    if await _allowed(m, bot):
        await _set_media(m, bot, m.caption.split()[1].lower(), m)


@dp.message(Command("flag"))
async def cmd_flag(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    p = (command.args or "").rsplit(" ", 1)
    if len(p) != 2:
        await m.answer("Формат: /flag Флай акулки 🇮🇹")
        return
    _load().setdefault("flags", {})[norm(p[0])] = p[1].strip()
    _save()
    await m.answer("✅ Флаг сохранён")


# ---------- ник хозяина матча (приватка / друзья в Roblox) ----------
async def ai_moderate(text: str):
    """True — можно публиковать, False — нельзя, None — ИИ недоступен."""
    if not ai_enabled():
        return None
    import aiohttp
    prompt = ("Это никнейм игрока Roblox, его опубликуют в футбольном Telegram-канале. Запрещено: порнография, "
              "оскорбления, мат, расизм, реклама, ссылки, призывы к насилию. "
              f"Ник: {json.dumps(text, ensure_ascii=False)}\n"
              'Ответь ТОЛЬКО JSON: {"ok": true} если ник нормальный, иначе {"ok": false}.')
    body = {"model": AI_MODEL, "temperature": 0, "max_tokens": 100, "messages": [{"role": "user", "content": prompt}]}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as sess:
            async with sess.post(AI_URL, json=body, headers={"Authorization": f"Bearer {AI_KEY}"}) as r:
                data = await r.json(content_type=None)
        mt = re.search(r"\{.*?\}", data["choices"][0]["message"]["content"] or "", re.S)
        return bool(json.loads(mt.group(0)).get("ok"))
    except Exception:
        logging.warning("ИИ-модерация ника не ответила", exc_info=True)
        return None


async def roblox_exists(nick: str):
    """True/False — есть ли такой пользователь в Roblox; None — не смогли спросить."""
    import aiohttp
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=8)) as sess:
            async with sess.post("https://users.roblox.com/v1/usernames/users",
                                 json={"usernames": [nick], "excludeBannedUsers": True}) as r:
                data = await r.json(content_type=None)
        return bool(data.get("data"))
    except Exception:
        return None


async def ask_nick(bot: Bot, post_id):
    """Обе команды отписались — просим у хозяина матча (Вип) ник для приглашения в друзья."""
    st = _load()
    tour = st.get("tour")
    if not tour or not st.get("nickflow", False):
        return
    m = next((x for x in tour["matches"] if str(x.get("post")) == str(post_id)), None)
    if not m or m.get("nick_asked") or m["res"]:
        return
    m["nick_asked"] = True
    reps = st["reps"].get(norm(m["vip"]), [])
    sent = 0
    for uid in reps:
        try:
            await bot.send_message(uid, f"🏟 Ваш клуб ({m['vip']}) — хозяин матча {m['a']} / {m['b']} ({m['time']} МСК). "
                                        "Пришлите ник Roblox, кому кидать приглашение (в друзья/приватку). "
                                        "Только сам ник, одним сообщением.")
            st.setdefault("nick_wait", {})[str(uid)] = {"a": m["a"], "b": m["b"], "time": m["time"],
                                                          "vip": m["vip"], "post": post_id}
            sent += 1
        except Exception:
            pass
    _save()
    if not sent:
        await bot.send_message(ADMIN_CHAT, f"⚠️ Обе команды отписались ({m['a']} / {m['b']}), но у хозяина «{m['vip']}» нет "
                                           "представителя в боте (или он не нажал /start) — ник не спросить.")


@dp.message(F.chat.type == "private", F.text, ~F.text.startswith("/"))
async def on_nick(m: Message, bot: Bot):
    st = _load()
    w = st.get("nick_wait", {}).get(str(m.from_user.id))
    if not w:
        from aiogram.exceptions import SkipHandler
        raise SkipHandler()
    nick = m.text.strip().lstrip("@")
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", nick):
        await m.answer("Ник Roblox: 3–20 символов, латиница, цифры, _ . Пришли только ник.")
        return
    if await ai_moderate(nick) is False:
        await m.answer("⛔ Такой ник публиковать нельзя. Пришли другой или напиши админам.")
        return
    if await roblox_exists(nick) is False:
        await m.answer("❓ Не нашёл такого ника в Roblox. Проверь написание и пришли ещё раз.")
        return
    text = (f"🏟 {w['a']} • 🆚 • {w['b']} ({w['time']} МСК)\n\n"
            f"Хозяин матча: {w['vip']}\nНик Roblox для приглашения: {nick}\nДобавляйте в друзья.")
    await send_post(bot, text)
    for k in [k for k, v in st["nick_wait"].items() if v["post"] == w["post"]]:
        st["nick_wait"].pop(k, None)
    _save()
    await m.answer("✅ Опубликовал ник в канале.")
    opp = w["b"] if norm(w["vip"]) == norm(w["a"]) else w["a"]
    for uid in st["reps"].get(norm(opp), []):
        try:
            await bot.send_message(uid, f"🏟 Ник хозяина матча ({w['vip']}): {nick}. Добавляйте в друзья.")
        except Exception:
            pass


@dp.message(Command("nickflow"))
async def cmd_nickflow(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower()
    st = _load()
    if arg in ("on", "off"):
        st["nickflow"] = arg == "on"
        _save()
    await m.answer("🏟 Запрос ника у хозяина матча после отписей: " + ("ВКЛ" if st.get("nickflow") else "ВЫКЛ") +
                   "\n/nickflow on · /nickflow off")


@dp.message(Command("style"))
async def cmd_style(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower()
    st = _load()
    if arg in ("fm", "tftm"):
        st["style"] = "fm" if arg == "fm" else ""
        _save()
    await m.answer("🎨 Вид расписания для /tour: " + ("fm (📌 рассписание, 🆚, Вип справа)" if st.get("style") == "fm" else "tftm (флаги, Вип слева)") +
                   "\n/style fm · /style tftm")


@dp.message(Command("confirm"))
async def cmd_confirm(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower()
    st = _load()
    if arg in ("on", "off"):
        st["confirm"] = arg == "on"
        _save()
    on = st.get("confirm", True)
    await m.answer("🔒 Подтверждение отписей админами: " + ("ВКЛ (отпись не от представителя ждёт кнопку)" if on else
                   "ВЫКЛ (любая отпись принимается сразу, в админ-группу кнопки не приходят)") + "\n/confirm on · /confirm off")


@dp.message(Command("auto"))
async def cmd_auto(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    arg = (command.args or "").strip().lower()
    st = _load()
    if arg in ("on", "off"):
        st["auto"] = arg == "on"
        _save()
    await m.answer(f"⚙️ Автоматика (тех. поражения и следующие туры): {'включена' if st.get('auto', True) else 'выключена'}\n"
                   "/auto on · /auto off")


async def apply_move(bot: Bot, tour: dict, mm: dict, new_time: str):
    """Меняет время матча, правит пост расписания. Возвращает старое время или бросает исключение."""
    old = mm["time"]
    mm["time"] = new_time
    mm["checked"] = False
    mm["reminded"] = False
    mm["armed"] = datetime.now(MSK) < _match_dt(tour, mm) - timedelta(minutes=TP_BEFORE_MIN)
    text = render_schedule(tour)
    try:
        await edit_post(bot, _channel(), tour["sched_post"], text, tour.get("sched_caption", False), [])
    except Exception:
        mm["time"] = old
        raise
    _load()["posts"][str(tour["sched_post"])]["text"] = text
    _save()
    return old


@dp.message(Command("perenos"))
async def cmd_perenos(m: Message, command: CommandObject, bot: Bot):
    if not await _allowed(m, bot):
        return
    mt = re.match(r"^(.+?)\s+(\d{1,2})[:.](\d{2})\s*$", command.args or "")
    tour = _load().get("tour")
    if not mt or not tour:
        await m.answer("Формат: /perenos Лилль 18:30 (нужен активный тур)")
        return
    mm = _find_match(tour, mt.group(1))
    if not mm:
        await m.answer("Не нашёл матч этой команды в туре")
        return
    try:
        old = await apply_move(bot, tour, mm, f"{int(mt.group(2)):02d}:{mt.group(3)}")
    except Exception as e:
        await m.answer(f"⚠️ Не смог изменить пост: {e}")
        return
    await m.answer(f"🕐 {mm['a']} / {mm['b']}: {old} → {mm['time']}")


# ---------- запрос переноса от представителя (в лс боту) ----------
def _my_teams(uid: int) -> list:
    return [t for t, u in _load()["reps"].items() if uid in u]


@dp.message(F.chat.type == "private", F.text, F.text.regexp(r"(?i)^\s*перенос\s+\d{1,2}[:.]\d{2}\s*$"))
async def req_move(m: Message, bot: Bot):
    st = _load()
    tour = st.get("tour")
    mt = re.search(r"(\d{1,2})[:.](\d{2})", m.text)
    new_time = f"{int(mt.group(1)):02d}:{mt.group(2)}"
    mine = _my_teams(m.from_user.id)
    mm = None
    if tour and mine:
        for x in tour["matches"]:
            if not x["res"] and (norm(x["a"]) in mine or norm(x["b"]) in mine):
                mm = x
                break
    if not mm:
        await m.answer("Не нашёл твой матч в текущем туре. Ты должен быть представителем команды (это назначают админы).")
        return
    me = mm["a"] if norm(mm["a"]) in mine else mm["b"]
    opp = mm["b"] if me == mm["a"] else mm["a"]
    st["seq"] += 1
    pid = str(st["seq"])
    st["pending_move"] = st.get("pending_move", {})
    st["pending_move"][pid] = {"a": mm["a"], "b": mm["b"], "time": new_time, "by": me, "uid": m.from_user.id}
    _save()
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Согласиться", callback_data=f"mv:y:{pid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"mv:n:{pid}"),
    ]])
    txt = f"🔄 {me} просит перенести матч {mm['a']} / {mm['b']} с {mm['time']} на {new_time} (МСК)."
    sent = 0
    for uid in st["reps"].get(norm(opp), []):
        try:
            await bot.send_message(uid, txt + "\nСогласны?", reply_markup=kb)
            sent += 1
        except Exception:
            pass
    if sent:
        await m.answer(f"Отправил запрос команде {opp}. Ответ пришлю сюда.")
        await bot.send_message(ADMIN_CHAT, "ℹ️ " + txt + f"\nЖдём ответ {opp}.")
    else:
        await bot.send_message(ADMIN_CHAT, "❓ " + txt + f"\nПредставителей {opp} в боте нет — решите вы.", reply_markup=kb)
        await m.answer("У соперника нет представителя в боте — запрос ушёл админам.")


@dp.callback_query(F.data.startswith("mv:"))
async def on_move_answer(c: CallbackQuery, bot: Bot):
    _, act, pid = c.data.split(":", 2)
    st = _load()
    p = st.get("pending_move", {}).get(pid)
    if not p:
        await c.answer("Уже обработано")
        return
    opp = p["b"] if p["by"] == p["a"] else p["a"]
    if c.from_user.id not in st["reps"].get(norm(opp), []) and not await is_admin(bot, ADMIN_CHAT, c.from_user.id):
        await c.answer("Это решает соперник или админы", show_alert=True)
        return
    st["pending_move"].pop(pid, None)
    _save()
    tour = st.get("tour")
    mm = None
    if tour:
        for x in tour["matches"]:
            if {x["a"], x["b"]} == {p["a"], p["b"]}:
                mm = x
    if act == "y" and mm and not mm["res"]:
        try:
            old = await apply_move(bot, tour, mm, p["time"])
        except Exception as e:
            await bot.send_message(ADMIN_CHAT, f"⚠️ Перенос согласован, но пост не изменился: {e}")
            await c.answer()
            return
        await send_post(bot, f"🔄 ПЕРЕНОС МАТЧА\n\n{mm['a']} / {mm['b']}\n{old} → {p['time']} (МСК)\nПо договорённости команд")
        note, back = "✅ Перенос согласован", f"✅ {opp} согласились: матч в {p['time']}"
    else:
        note, back = "❌ Перенос отклонён", f"❌ {opp} отклонили перенос"
    try:
        await c.message.edit_text((c.message.text or "") + f"\n\n{note}")
    except Exception:
        pass
    try:
        await bot.send_message(p["uid"], back)
    except Exception:
        pass
    await bot.send_message(ADMIN_CHAT, f"{note}: {p['a']} / {p['b']} → {p['time']}")
    await c.answer()


@dp.message(Command("check"))
async def cmd_check(m: Message, bot: Bot):
    if not await _allowed(m, bot):
        return
    st = _load()
    lines = ["🔎 ПРОВЕРКА БОТА ЛИГИ", ""]
    me = await bot.me()

    async def rights(target, name, need_post):
        try:
            cm = await bot.get_chat_member(target, me.id)
        except Exception as e:
            lines.append(f"❌ {name}: бот не видит чат ({str(e)[:60]}). Добавьте бота и сделайте администратором.")
            return None
        if cm.status not in ("administrator", "creator"):
            lines.append(f"❌ {name}: бот не админ. Сделайте его администратором.")
            return cm
        if need_post and getattr(cm, "can_post_messages", True) is False:
            lines.append(f"❌ {name}: у бота нет права «Публикация сообщений».")
        elif need_post and getattr(cm, "can_edit_messages", True) is False:
            lines.append(f"⚠️ {name}: нет права «Редактирование сообщений» — ✅ под отписью не будут ставиться.")
        else:
            lines.append(f"✅ {name}: бот админ, права в порядке.")
        return cm

    ch = CHANNEL_USERNAME if str(CHANNEL_USERNAME).lstrip("-").isdigit() else "@" + str(CHANNEL_USERNAME).lstrip("@")
    await rights(ch, f"Канал {ch}", True)
    await rights(ADMIN_CHAT, "Группа админов", False)
    lines.append("")
    lines.append(("✅" if st.get("auto", True) else "❌") + " Автоматика: " + ("включена" if st.get("auto", True) else "ВЫКЛЮЧЕНА — включить: /auto on"))
    lines.append(("✅" if ai_enabled() else "⚠️") + " ИИ-помощник: " + ("включён" if ai_enabled() else "выключен (/ai on); бот работает и без него"))
    lines.append(f"{'✅' if st['reps'] else '⚠️'} Представителей клубов: {len(st['reps'])}"
                 + ("" if st["reps"] else " — добавьте: /rep Клуб @username"))
    lines.append(f"{'✅' if st['posts'] else '⚠️'} Постов канала запомнено: {len(st['posts'])}"
                 + ("" if st["posts"] else " — бот запоминает посты, которые вышли ПОСЛЕ добавления в канал админом"))
    tour = st.get("tour")
    lines.append(f"📅 Тур: {tour['title']} ({len(tour['matches'])} матчей)" if tour else "📅 Активного тура нет — создайте: /tour")
    await m.answer("\n".join(lines))


@dp.message(Command("raspis"))
async def cmd_raspis(m: Message, bot: Bot):
    if not await _allowed(m, bot):
        return
    tour = _load().get("tour")
    if not tour:
        await m.answer("Активного тура нет. Создать: /tour")
        return
    lines = [f"📅 {_fmt_date(tour['date'])} · {tour['title']}"]
    for mm in tour["matches"]:
        s = _status_of(mm["post"])
        if not mm.get("post"):
            ma = mb = "⏳"
        else:
            ma, mb = (OK if s.get(norm(mm["a"])) else NO), (OK if s.get(norm(mm["b"])) else NO)
        r = mm["res"]
        tail = f" → {r['w'] or 'ничья'} {r['score']}{' (ТП)' if r['tp'] else ''}" if r else ""
        lines.append(f"{mm['time']}  {mm['a']} {ma} — {mm['b']} {mb}{tail}")
    await m.answer("\n".join(lines))


# ---------- комментарии под постом ----------
def _origin_post_id(m: Message):
    fo = getattr(m, "forward_origin", None)
    return getattr(fo, "message_id", None) or getattr(m, "forward_from_message_id", None)


@dp.message(F.chat.type.in_({"group", "supergroup"}), F.is_automatic_forward)
async def on_auto_forward(m: Message):
    """Канал → чат обсуждений: запоминаем, какой пост канала лежит под каким сообщением."""
    pid = _origin_post_id(m)
    if pid:
        st = _load()
        st["threads"][str(m.message_id)] = pid
        _save()


@dp.message(F.chat.type.in_({"group", "supergroup"}), F.chat.id != ADMIN_CHAT,
            F.reply_to_message, F.text, ~F.text.startswith("/"))
async def on_comment(m: Message, bot: Bot):
    st = _load()
    root = m.reply_to_message
    thread = getattr(m, "message_thread_id", None) or root.message_id
    post_id = st["threads"].get(str(thread)) or st["threads"].get(str(root.message_id)) or _origin_post_id(root)
    post = st["posts"].get(str(post_id)) if post_id else None
    if not post:
        if SHARED:
            from aiogram.exceptions import SkipHandler
            raise SkipHandler()
        return
    marks = parse_marks(post["text"])
    teams = find_teams_in_comment(m.text, marks, st.get("alias"))
    uid = m.from_user.id if m.from_user else 0
    if len(teams) > 1:           # непонятно, про какую команду
        return
    if not teams:
        # правила ничего не нашли — подключаем ИИ (только для коротких комментариев, с паузой на человека)
        open_teams = [n for n, mk in marks if mk == NO]
        now = time.time()
        if not open_teams or len(m.text) > 300 or not ai_enabled() or now - _ai_last.get(uid, 0) < 20:
            return
        _ai_last[uid] = now
        res = await ai_classify(m.text, open_teams)
        if not res:
            return
        team, action, conf = res
        ai_journal({"t": int(now), "by": who(m), "text": m.text[:200], "team": team, "action": action, "conf": conf})
        if conf < AI_MIN_CONF:
            return
        if action == "decline":
            await bot.send_message(ADMIN_CHAT, f"🤖 {team} похоже отказывается: «{m.text[:200]}»\nОт: {who(m)} {m.get_url() or ''}",
                                   disable_web_page_preview=True)
            return
    else:
        team = teams[0]
    trusted = (not st.get("confirm", True)) or uid in st["reps"].get(norm(team), []) or await is_admin(bot, m.chat.id, uid)
    if trusted:
        await apply_mark(bot, post_id, team, who(m))
        return
    # не представитель — на подтверждение админам
    st["seq"] += 1
    pid = str(st["seq"])
    st["pending"][pid] = {"post": post_id, "team": team, "by": who(m), "uid": uid}
    _save()
    try:
        link = m.get_url() or ""
    except Exception:
        link = ""
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"lg:y:{pid}"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data=f"lg:n:{pid}"),
    ]])
    await bot.send_message(ADMIN_CHAT, f"📝 Отпись: {team}\nОт: {who(m)}\nТекст: {m.text[:200]}\n{link}",
                           reply_markup=kb, disable_web_page_preview=True)


async def apply_mark(bot: Bot, post_id, team: str, by: str):
    st = _load()
    post = st["posts"].get(str(post_id))
    if not post:
        await bot.send_message(ADMIN_CHAT, f"⚠️ Пост {post_id} не найден в памяти бота — поправьте вручную: {team} ✅")
        return
    new = mark_done(post["text"], team)
    if new == post["text"]:
        return                       # уже ✅ или названия нет
    try:
        await edit_post(bot, st.get("channel_id") or f"@{CHANNEL_USERNAME}", int(post_id),
                        new, post["caption"], post["ents"])
    except Exception as e:
        logging.exception("не удалось изменить пост лиги")
        await bot.send_message(ADMIN_CHAT, f"⚠️ Не смог изменить пост ({e}). "
                                           "Бот должен быть админом канала с правом редактирования.")
        return
    post["text"] = new
    _save()
    left = [n for n, mk in parse_marks(new) if mk == NO]
    tail = f"Осталось: {', '.join(left)}" if left else "Все отписались ✅"
    await bot.send_message(ADMIN_CHAT, f"✅ {team} отписан(а) ({by}). {tail}")
    if not left:
        await ask_nick(bot, post_id)


@dp.callback_query(F.data.startswith("lg:"))
async def on_confirm(c: CallbackQuery, bot: Bot):
    if not await is_admin(bot, ADMIN_CHAT, c.from_user.id):
        await c.answer("Только админы", show_alert=True)
        return
    _, act, pid = c.data.split(":", 2)
    st = _load()
    p = st["pending"].pop(pid, None)
    _save()
    if not p:
        await c.answer("Уже обработано")
        return
    if act == "y":
        await apply_mark(bot, p["post"], p["team"], p["by"])
        note = f"✅ Подтвердил {c.from_user.full_name}"
    else:
        note = f"❌ Отклонил {c.from_user.full_name}"
    try:
        await c.message.edit_text((c.message.text or "") + f"\n\n{note}")
    except Exception:
        pass
    await c.answer()


# ---------- расписание и результаты своими словами (ИИ понимает, код применяет) ----------
_ff_last: dict = {}
_SCORE_RE = re.compile(r"\d+\s*[:\-–—]\s*\d+")
_TIME_RE = re.compile(r"\b\d{1,2}[:.]\d{2}\b")


async def ai_json(prompt: str, max_tokens: int = 700, image_b64: str = ""):
    """Просит ИИ ответить JSON-объектом. None — ИИ недоступен или ответил не по формату."""
    if not ai_enabled():
        return None
    import aiohttp
    content = prompt
    if image_b64:
        content = [{"type": "text", "text": prompt},
                   {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
    body = {"model": AI_MODEL, "temperature": 0, "max_tokens": max_tokens,
            "messages": [{"role": "user", "content": content}]}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=60)) as sess:
            async with sess.post(AI_URL, json=body, headers={"Authorization": f"Bearer {AI_KEY}"}) as r:
                data = await r.json(content_type=None)
        content = data["choices"][0]["message"]["content"] or ""
        a, b = content.find("{"), content.rfind("}")
        return json.loads(content[a:b + 1])
    except Exception:
        logging.warning("ИИ не разобрал сообщение админа", exc_info=True)
        return None


def _resolve(name: str) -> str:
    """Клуб/страна → каноническое название (учитывает алиасы из /groups)."""
    st = _load()
    return norm(st.get("alias", {}).get(norm(name), name))


def _parse_date(txt):
    mt = re.match(r"^\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4}))?\s*$", str(txt or ""))
    if not mt:
        return None
    d, mo = int(mt.group(1)), int(mt.group(2))
    y = int(mt.group(3)) if mt.group(3) else datetime.now(MSK).year
    y += 2000 if y < 100 else 0
    try:
        return datetime(y, mo, d).strftime("%Y-%m-%d")
    except ValueError:
        return None


async def ff_handle(bot: Bot, text: str, by: str, allow_schedule: bool = True, image_b64: str = ""):
    """Понимает текст админа (результаты / расписание). Возвращает ответ админам или None, если это не по теме."""
    st = _load()
    tour = st.get("tour")
    known = [f"{x['a']} / {x['b']}" for x in tour["matches"] if not x["res"]] if tour else []
    prompt = (
        "Это сообщение админа футбольной лиги в Telegram. Определи тип: results (результаты сыгранных матчей), "
        "schedule (расписание нового тура: пары команд и время) или other (что-то другое).\n"
        f"Матчи текущего тура без результата (названия бери ровно как здесь): {json.dumps(known, ensure_ascii=False)}\n"
        f"Сообщение: {json.dumps(text, ensure_ascii=False)}\n"
        + ("К сообщению приложен скриншот: прочитай с него названия команд и итоговый счёт матча (type results).\n" if image_b64 else "") +
        'Ответь ТОЛЬКО JSON: {"type":"results|schedule|other","confidence":0..1,'
        '"results":[{"a":"команда","b":"команда","sa":число,"sb":число}],'
        '"schedule":{"date":"ДД.ММ.ГГ или null","time":"ЧЧ:ММ время первого матча или null","title":"название тура или null",'
        '"pairs":[["команда 1","команда 2"]]}}. В results включай только матчи из списка выше. '
        "Если не уверен — type other."
    )
    res = await ai_json(prompt, image_b64=image_b64)
    if not res or res.get("type") not in ("results", "schedule"):
        return None
    conf = float(res.get("confidence") or 0)
    ai_journal({"t": int(time.time()), "by": by, "text": text[:200], "team": "—", "action": res.get("type"), "conf": conf})
    if res["type"] == "schedule" and not allow_schedule:
        return None
    if conf < AI_MIN_CONF:
        return "🤔 Не уверен, что понял. Напиши командой: /res Клуб 2:1 Клуб или /tour …"
    if res["type"] == "results" and tour:
        done, bad = [], []
        for r in res.get("results") or []:
            try:
                a, b, sa, sb = str(r["a"]), str(r["b"]), int(r["sa"]), int(r["sb"])
            except Exception:
                continue
            mm = next((x for x in tour["matches"] if not x["res"] and
                       {_resolve(a), _resolve(b)} == {_resolve(x["a"]), _resolve(x["b"])}), None)
            if not mm or not (0 <= sa < 100 and 0 <= sb < 100):
                bad.append(f"{a} {sa}:{sb} {b}")
                continue
            if _resolve(a) != _resolve(mm["a"]):
                sa, sb = sb, sa
            if sa == sb and not mm.get("group"):
                bad.append(f"{mm['a']} {sa}:{sb} {mm['b']} (ничья в плей-офф)")
                continue
            winner = None if sa == sb else (mm["a"] if sa > sb else mm["b"])
            done.append(f"{mm['a']} {sa}:{sb} {mm['b']}")
            await record_result(bot, tour, mm, winner, f"{sa}:{sb}", False, sa, sb)
        if not done and not bad:
            return None
        out = ("✅ Записал: " + "; ".join(done)) if done else "Не нашёл в туре таких матчей."
        if bad:
            out += "\n⚠️ Не принял: " + "; ".join(bad)
        return out
    if res["type"] == "schedule":
        sc = res.get("schedule") or {}
        pairs = [(str(p[0]).strip(), str(p[1]).strip()) for p in (sc.get("pairs") or []) if len(p) == 2 and p[0] and p[1]]
        date_iso = _parse_date(sc.get("date"))
        tm = re.match(r"^\s*(\d{1,2})[:.](\d{2})\s*$", str(sc.get("time") or ""))
        if not pairs or not date_iso or not tm:
            return ("Расписание понял, но не хватает даты или времени первого матча. "
                    "Напиши, например: «23.11.26 17:00» и пары.")
        if tour and not tour.get("advanced") and any(not x["res"] for x in tour["matches"]):
            return "Предыдущий тур ещё не закончен: пришли результаты (или /tourdel, чтобы сбросить)."
        await publish_tour(bot, date_iso, f"{int(tm.group(1)):02d}:{tm.group(2)}", str(sc.get("title") or "тур").strip(),
                           pairs, style=st.get("style", ""))
        return f"✅ Выложил расписание: {len(pairs)} матч."
    return None


@dp.message(F.text, ~F.text.startswith("/"), (F.chat.id == ADMIN_CHAT) | (F.chat.type == "private"))
async def on_admin_text(m: Message, bot: Bot):
    from aiogram.exceptions import SkipHandler
    # только админы/владелец и только то, что похоже на результаты или расписание
    looks_res = bool(_SCORE_RE.search(m.text))
    looks_sch = bool(_TIME_RE.search(m.text)) and ("\n" in m.text or len(m.text) > 25)
    if not (looks_res or looks_sch) or not await _allowed(m, bot) or not ai_enabled():
        raise SkipHandler()
    uid = m.from_user.id
    if time.time() - _ff_last.get(uid, 0) < 8:
        raise SkipHandler()
    _ff_last[uid] = time.time()
    reply = await ff_handle(bot, m.text, who(m))
    if reply is None:
        raise SkipHandler()
    await m.answer(reply)


async def _photo_b64(bot: Bot, m: Message) -> str:
    """Скачивает самое большое фото сообщения и отдаёт base64 (для ИИ, который видит картинки)."""
    try:
        f = await bot.get_file(m.photo[-1].file_id)
        buf = await bot.download_file(f.file_path)
        return base64.b64encode(buf.read()).decode()
    except Exception:
        logging.warning("не удалось скачать фото", exc_info=True)
        return ""


@dp.message(F.photo, (F.chat.id == ADMIN_CHAT) | (F.chat.type == "private"))
async def on_admin_photo(m: Message, bot: Bot):
    """Скриншот счёта от админа: ИИ читает команды и счёт и записывает результат."""
    from aiogram.exceptions import SkipHandler
    tour = _load().get("tour")
    if (not tour or not any(not x["res"] for x in tour["matches"]) or not ai_enabled()
            or not await _allowed(m, bot) or (SHARED and not m.caption)):
        raise SkipHandler()
    uid = m.from_user.id
    if time.time() - _ff_last.get(uid, 0) < 8:
        raise SkipHandler()
    _ff_last[uid] = time.time()
    img = await _photo_b64(bot, m)
    if not img:
        raise SkipHandler()
    reply = await ff_handle(bot, m.caption or "", who(m), allow_schedule=False, image_b64=img)
    if reply is None:
        raise SkipHandler()
    await m.answer(reply)


async def channel_results(bot: Bot, m: Message):
    """Админ написал результаты постом в канале — бот прочитает и запишет (ответ уходит в админ-группу)."""
    text = m.text or m.caption or ""
    has_img = bool(getattr(m, "photo", None))
    if not (_SCORE_RE.search(text) or has_img) or not ai_enabled() or not _load().get("tour"):
        return
    try:
        img = await _photo_b64(bot, m) if has_img else ""
        reply = await ff_handle(bot, text, "пост в канале", allow_schedule=False, image_b64=img)
    except Exception:
        logging.exception("не удалось разобрать пост канала")
        return
    if reply:
        await bot.send_message(ADMIN_CHAT, "📣 Из поста в канале: " + reply)


async def run():
    bot = Bot(TOKEN)
    logging.info("Бот лиги запущен")
    asyncio.create_task(scheduler(bot))
    await dp.start_polling(bot, handle_signals=False)
'''


# ===================== МИСТИК-РЕЖИМ (флаг "mystic" в конфиге бота) =====================
# Каждую ночь в 3:00 МСК (время меняется командой) в админ-группу приходит жуткая «заявка» от имени владельца:
# за 3 минуты — зловещий знак, потом заявка с картинкой и текстом от нейросети (обращается к кому-то из админов по
# имени), счётчик «просмотрели», глитчи, таймер. Кто нажмёт «Принять» — получает 9 варнов, чёрный список, снятие
# с админки канала и кик из админ-группы (вернуться можно по ссылке). Не успели за 15 минут — заявка «исчезает».
# Владельцы и cfg["mystic"]["immune"] под удар не попадают. Всё откатывается /mystic undo.
# Конфиг: "mystic": {"fake_id": ..., "fake_name": "...", "immune": [id,...], "timeout_min": 15}
MYSTIC_FILE = "/data/mystic.json" if os.path.isdir("/data") else "mystic.json"
MYSTIC_WARNS = 9
MYST_DRY = set()      # (chat, msg) тестовых заявок: ничего реального не применяется
MYST_ACTIVE = {}      # (chat, msg) -> {"views": n}
MYSTIC_FALLBACK_TEXTS = [
    "Это я. {name}, ты же читаешь это прямо сейчас. Не оборачивайся. Принимай заявку.",
    "Я уже внутри бота. Слышишь тишину? Это я. Нажми «Принять» — и я перестану стучать.",
    "Три часа ночи. Свет экрана — единственный в комнате. Я стою за твоей спиной, {name}. ПРИНИМАЙ.",
    "Это не я пишу. Мне разрешили сказать одно слово. Принимай. Пока дверь ещё закрыта.",
    "Холодно, правда? Это не окно. Я рядом, {name}. Я всегда был в этом чате. Принимай.",
    "Ты не заметил, когда погас свет в коридоре? Я заметил. Нажми «Принять». Не заставляй меня подходить ближе.",
    "Тссс. Не пиши в чат. Они ещё не знают, что я здесь. Только ты. Принимай, {name}.",
    "Я слышу, как ты дышишь. Быстрее, чем минуту назад. Принимай заявку.",
]
MYSTIC_OMENS = ["🕯 …", "…свет мигнул.", "👁 кто-то онлайн.", "…тишина.", "🌑 уже скоро."]
MYSTIC_THEMES = ["шаги в тёмном коридоре", "холодное дыхание на шее", "свет экрана в тёмной комнате",
                 "скрип двери за спиной", "тишина, как перед грозой", "чужой взгляд из экрана телефона",
                 "голос из соседней комнаты, где никого нет", "тень, которая стоит не там, где должна"]


def zalgo(text: str, level: int = 3) -> str:
    marks = [chr(c) for c in list(range(0x300, 0x36F))]
    return "".join(ch + "".join(random.choice(marks) for _ in range(random.randint(0, level))) if ch.strip() else ch
                   for ch in text)


def mystic_state() -> dict:
    try:
        st = load_json(MYSTIC_FILE)
    except Exception:
        st = {}
    if not isinstance(st, dict):
        st = {}
    st.setdefault("enabled", True)
    st.setdefault("victims", [])
    st.setdefault("time", "03:00")
    st.setdefault("nights", 0)
    return st


def mystic_save(st: dict):
    try:
        atomic_dump(MYSTIC_FILE, st)
    except Exception:
        logging.exception("mystic: не удалось сохранить состояние")


def mystic_immune(cfg: dict, uid: int) -> bool:
    my = cfg.get("mystic") or {}
    return uid in (cfg.get("owners") or []) or uid in (my.get("immune") or []) or uid == my.get("fake_id")


def mystic_pick_name(bot: Bot) -> str:
    """Случайное имя кого-то из админов, кого бот уже видел (для личного обращения)."""
    cfg = CONFIGS.get(bot.id, {})
    names = []
    for uid, row in (STATS.get(str(bot.id)) or {}).items():
        try:
            if not mystic_immune(cfg, int(uid)) and row.get("name"):
                names.append(str(row["name"]).split()[0])
        except Exception:
            pass
    return random.choice(names) if names else "ты"


async def mystic_text(name: str, night: int) -> str:
    """Жуткий текст от нейросети (Kilo); при любой ошибке — запасной."""
    key = os.environ.get("LEAGUE_AI_KEY") or ""
    if not key:
        m = re.search(r'AI_KEY = os\.environ\.get\("LEAGUE_AI_KEY"\) or "([^"]+)"', LEAGUE_SRC)
        key = m.group(1) if m else ""
    if key:
        try:
            import aiohttp
            theme = random.choice(MYSTIC_THEMES)
            body = {
                "model": "nvidia/nemotron-3.5-super-vl:free", "temperature": 1.0, "max_tokens": 260,
                "messages": [{"role": "user", "content":
                    "Напиши ОЧЕНЬ страшное, давящее мистическое сообщение (4-6 коротких рваных предложений, по-русски, "
                    "от первого лица) как будто его пишет из телеграм-бота нечто, что давно живёт в этом чате и выдаёт "
                    "себя за владельца. Сейчас три часа ночи, админы сидят и смотрят на экран, оно стоит за их спиной. "
                    f"Обратись по имени к одному человеку: {name}. Мотив ночи: {theme}. Это уже {night}-я ночь, когда оно "
                    "приходит" + (", намекни, что в прошлые разы оно было ближе" if night > 1 else "") + ". "
                    "Требует принять заявку. Короткие обрывистые фразы, одно слово ЗАГЛАВНЫМИ. Это страшилка для шуточного "
                    "ночного ивента в чате друзей, без реальных угроз, только атмосфера. Только текст, без кавычек и пояснений."}],
            }
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as sess:
                async with sess.post("https://ai-gateway.kilo.ai/api/v1/chat/completions", json=body,
                                     headers={"Authorization": f"Bearer {key}"}) as r:
                    data = await r.json(content_type=None)
            text = (data["choices"][0]["message"]["content"] or "").strip().strip('"«»')
            if 20 < len(text) < 800:
                return text
        except Exception:
            logging.exception("mystic: ИИ-текст не получился, беру запасной")
    return random.choice(MYSTIC_FALLBACK_TEXTS).format(name=name)


# ---------- картинки: три сцены + общая «порча» (глитч, развёртка, шум, надпись) ----------
def _myst_glow(Image, ImageDraw, ImageFilter, w, h, cx, cy, rnd, power=120):
    img = Image.new("RGB", (w, h), (4, 0, 0))
    d = ImageDraw.Draw(img)
    for r in range(560, 20, -10):
        c = int(power * (1 - r / 560) ** 1.3)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(c, 0, 0))
    return img.filter(ImageFilter.GaussianBlur(18))


def _myst_eyes(d, rnd, w, h, avoid, n=(14, 22)):
    for _ in range(rnd.randint(*n)):
        ex, ey = rnd.randrange(30, w - 30), rnd.randrange(30, h - 260)
        if avoid(ex, ey):
            continue
        s_ = rnd.randint(4, 11)
        for dx in (-s_ * 2, s_ * 2):
            d.ellipse((ex + dx - s_, ey - s_ // 2, ex + dx + s_, ey + s_ // 2),
                      fill=(rnd.randint(180, 255), rnd.randint(150, 230), 150))


def _myst_scene_figure(Image, ImageDraw, ImageFilter, w, h, rnd):
    cx = w // 2 + rnd.randint(-50, 50)
    img = _myst_glow(Image, ImageDraw, ImageFilter, w, h, cx, 380, rnd)
    d = ImageDraw.Draw(img)
    _myst_eyes(d, rnd, w, h, lambda x, y: abs(x - cx) < 140 and 120 < y < 800)
    sil = (0, 0, 0)
    d.ellipse((cx - 85, 150, cx + 85, 360), fill=sil)
    d.polygon([(cx - 40, 340), (cx + 40, 340), (cx + 60, 420), (cx - 60, 420)], fill=sil)
    d.polygon([(cx - 330, h), (cx - 250, 430), (cx + 250, 430), (cx + 330, h)], fill=sil)
    for sgn in (-1, 1):
        d.line([(cx + sgn * 250, 450), (cx + sgn * 330, 800), (cx + sgn * 300, 1010)], fill=sil, width=22)
        for k in range(5):
            d.line([(cx + sgn * 300, 1010), (cx + sgn * (270 + k * 22), 1085 + rnd.randint(-12, 12))], fill=sil, width=5)
    for ex in (cx - 40, cx + 40):
        d.ellipse((ex - 17, 255 - 26, ex + 17, 255 + 26), fill=(245, 245, 235))
    d.polygon([(cx - 48, 305), (cx + 48, 305), (cx + 30, 345), (cx - 30, 345)], fill=(110, 0, 0))
    for i in range(-3, 4):
        d.line((cx + i * 13, 305, cx + i * 13, 345), fill=(240, 240, 230), width=3)
    return img


def _myst_scene_eye(Image, ImageDraw, ImageFilter, w, h, rnd):
    cx, cy = w // 2, h // 2 - 60
    img = _myst_glow(Image, ImageDraw, ImageFilter, w, h, cx, cy, rnd, 90)
    d = ImageDraw.Draw(img)
    _myst_eyes(d, rnd, w, h, lambda x, y: abs(x - cx) < 300 and abs(y - cy) < 230, (30, 46))
    d.ellipse((cx - 300, cy - 200, cx + 300, cy + 200), fill=(225, 220, 205))
    for _ in range(46):  # прожилки
        ang = rnd.random() * 6.283
        import math
        x1, y1 = cx + 290 * math.cos(ang), cy + 190 * math.sin(ang)
        x2, y2 = cx + rnd.randint(80, 200) * math.cos(ang + rnd.uniform(-.2, .2)), cy + rnd.randint(50, 130) * math.sin(ang + rnd.uniform(-.2, .2))
        d.line((x1, y1, x2, y2), fill=(rnd.randint(130, 190), 0, 0), width=rnd.randint(1, 3))
    px, py = rnd.randint(-40, 40), rnd.randint(-25, 25)
    d.ellipse((cx + px - 110, cy + py - 110, cx + px + 110, cy + py + 110), fill=(120, 0, 0))
    d.ellipse((cx + px - 30, cy + py - 90, cx + px + 30, cy + py + 90), fill=(0, 0, 0))   # вертикальный зрачок
    d.ellipse((cx + px - 60, cy + py - 70, cx + px - 30, cy + py - 40), fill=(240, 240, 240))
    return img


def _myst_scene_corridor(Image, ImageDraw, ImageFilter, w, h, rnd):
    vx, vy = w // 2 + rnd.randint(-40, 40), h // 2 - 100
    img = Image.new("RGB", (w, h), (3, 0, 0))
    d = ImageDraw.Draw(img)
    for i in range(14):  # стены, пол, потолок: полосы к точке схода
        t = i / 14
        col = int(10 + 38 * (1 - t))
        d.polygon([(0, 0), (vx, vy), (0, h)], fill=(col, 0, 0)) if i == 0 else None
    d.polygon([(0, 0), (vx - 90, vy - 70), (vx - 90, vy + 90), (0, h)], fill=(26, 3, 3))
    d.polygon([(w, 0), (vx + 90, vy - 70), (vx + 90, vy + 90), (w, h)], fill=(20, 2, 2))
    d.polygon([(0, 0), (w, 0), (vx + 90, vy - 70), (vx - 90, vy - 70)], fill=(12, 0, 0))
    d.polygon([(0, h), (w, h), (vx + 90, vy + 90), (vx - 90, vy + 90)], fill=(34, 6, 6))
    for k in range(1, 9):  # рёбра перспективы
        t = k / 9
        d.line((int(vx - 90 - t * (vx - 90)), int(vy - 70 - t * (vy - 70)), int(vx - 90 - t * (vx - 90)), int(vy + 90 + t * (h - vy - 90))), fill=(55, 8, 8), width=2)
        d.line((int(vx + 90 + t * (w - vx - 90)), int(vy - 70 - t * (vy - 70)), int(vx + 90 + t * (w - vx - 90)), int(vy + 90 + t * (h - vy - 90))), fill=(55, 8, 8), width=2)
    d.rectangle((vx - 90, vy - 70, vx + 90, vy + 90), fill=(0, 0, 0))                   # дальняя дверь
    gap = rnd.randint(14, 30)
    d.rectangle((vx - gap // 2, vy - 60, vx + gap // 2, vy + 90), fill=(150, 8, 8))     # щель с красным светом
    for ex in (vx - 5, vx + 5):
        d.ellipse((ex - 4, vy - 12, ex + 4, vy + 4), fill=(255, 245, 230))
    img = img.filter(ImageFilter.GaussianBlur(2))
    return img


def _myst_post(img, Image, ImageDraw, ImageFont, rnd, w, h):
    d = ImageDraw.Draw(img)
    for _ in range(14):  # подтёки
        x = rnd.randrange(w)
        d.line((x, 0, x + rnd.randint(-6, 6), rnd.randint(80, 480)), fill=(rnd.randint(90, 150), 0, 0), width=rnd.randint(3, 9))
    for _ in range(22):  # царапины
        x = rnd.randrange(w)
        d.line((x, rnd.randrange(h), x + rnd.randint(-120, 120), rnd.randrange(h)), fill=(rnd.randint(80, 170), 0, 0), width=rnd.randint(1, 3))
    for _ in range(rnd.randint(9, 15)):  # глитч-полосы
        y0 = rnd.randrange(0, h - 40)
        hh = rnd.randint(6, 48)
        dx = rnd.randint(-70, 70)
        strip = img.crop((0, y0, w, y0 + hh))
        img.paste(strip, (dx, y0))
        if rnd.random() < 0.4:
            r_, g_, b_ = strip.split()
            img.paste(Image.merge("RGB", (r_, b_, b_)), (-dx, y0))
    d = ImageDraw.Draw(img)
    for y in range(0, h, 4):
        d.line((0, y, w, y), fill=(0, 0, 0), width=1)
    px = img.load()
    for _ in range(90000):
        x, y = rnd.randrange(w), rnd.randrange(h)
        r0, g0, b0 = px[x, y]
        v = rnd.randrange(0, 70)
        px[x, y] = (min(255, r0 + v), min(255, g0 + v // 5), min(255, b0 + v // 5))
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf", 58)
    except Exception:
        try:
            font = ImageFont.load_default(58)
        except Exception:
            font = ImageFont.load_default()
    d = ImageDraw.Draw(img)
    phrase = rnd.choice(["ПРИНИМАЙ", "Я ЗДЕСЬ", "НЕ ОБОРАЧИВАЙСЯ", "ОН СМОТРИТ", "ОН УЖЕ В ЧАТЕ", "3:00", "ТЫ ПОСЛЕДНИЙ"])
    for dx, col in ((-5, (0, 220, 255)), (5, (255, 0, 0)), (0, (240, 240, 240))):
        d.text((w // 2 + dx, h - 70 + rnd.randint(-3, 3)), phrase, font=font, fill=col, anchor="mm")
    return img


def mystic_image(text: str = ""):
    """Страшная картинка, рисуется на лету: одна из трёх сцен, каждый раз разная. None, если нет Pillow."""
    try:
        import io
        from PIL import Image, ImageDraw, ImageFilter, ImageFont
    except Exception:
        return None
    try:
        w, h = 900, 1100
        rnd = random.Random()
        scene = rnd.choice([_myst_scene_figure, _myst_scene_eye, _myst_scene_corridor])
        img = scene(Image, ImageDraw, ImageFilter, w, h, rnd)
        img = _myst_post(img, Image, ImageDraw, ImageFont, rnd, w, h)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=88)
        return buf.getvalue()
    except Exception:
        logging.exception("mystic: картинка не нарисовалась")
        return None


def mystic_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Принять", callback_data="myst:y"),
        InlineKeyboardButton(text="❌ Отклонить", callback_data="myst:n"),
    ]])


async def mystic_type(bot: Bot, chat_id: int, lines: list, delay: float = 1.6):
    """Текст «печатается» построчно: одно сообщение, которое дописывается."""
    msg = None
    acc = ""
    for line in lines:
        acc = (acc + "\n" if acc else "") + line
        try:
            if msg is None:
                msg = await bot.send_message(chat_id, acc)
            else:
                await msg.edit_text(acc)
        except Exception:
            pass
        await asyncio.sleep(delay)
    return msg


async def mystic_edit(msg_or_call, text: str, kb=None):
    try:
        if msg_or_call.photo:
            await msg_or_call.edit_caption(caption=text[:1020], reply_markup=kb)
        else:
            await msg_or_call.edit_text(text[:4000], reply_markup=kb)
    except Exception:
        pass


async def mystic_watch(bot: Bot, msg, base: str, timeout_s: int):
    """Живая заявка: растут «просмотры», иногда глючит текст, по таймеру заявка исчезает."""
    key = ("myst", msg.chat.id, msg.message_id)
    t0 = time.monotonic()
    views = random.randint(1, 3)
    while True:
        await asyncio.sleep(random.randint(25, 45))
        if key in PROCESSED:
            return
        left = int(timeout_s - (time.monotonic() - t0))
        if left <= 0:
            PROCESSED.add(key)
            await mystic_edit(msg, zalgo("ЗАЯВКА ИСЧЕЗЛА", 6) + "\n\n" + zalgo("вы не успели", 4), None)
            await asyncio.sleep(3)
            try:
                await bot.send_message(msg.chat.id, "…вы не успели.\nЯ запомнил, кто молчал. 👁")
            except Exception:
                pass
            return
        views += random.randint(0, 2)
        line = f"👁 Просмотрели: {views}  ·  ⏳ {left // 60}:{left % 60:02d}"
        if random.random() < 0.35:
            line = zalgo(line, 3)
        await mystic_edit(msg, base + "\n\n" + line, mystic_kb())


async def mystic_fire(bot: Bot, dry: bool = False):
    cfg = CONFIGS.get(bot.id, {})
    my = cfg.get("mystic") or {}
    st = mystic_state()
    if not dry:
        st["nights"] = st.get("nights", 0) + 1
        mystic_save(st)
    name = mystic_pick_name(bot)
    chat = cfg["admin_chat"]
    try:
        await bot.send_chat_action(chat, "typing")  # «печатает…» перед появлением заявки
    except Exception:
        pass
    text_task = asyncio.create_task(mystic_text(name, max(1, st.get("nights", 1))))
    await asyncio.sleep(random.randint(6, 12))
    text = await text_task
    base = (f"📩 Новая заявка «Поиск игроков 📞»\n"
            f"От: {my.get('fake_name', 'Владелец')}, ID {my.get('fake_id', 0)}\n\n{text}")
    img = await asyncio.to_thread(mystic_image, text)
    try:
        if img and len(base) <= 940:
            from aiogram.types import BufferedInputFile
            msg = await bot.send_photo(chat, BufferedInputFile(img, "3am.jpg"), caption=base, reply_markup=mystic_kb())
        else:
            msg = await bot.send_message(chat, base, reply_markup=mystic_kb())
    except Exception:
        logging.exception("mystic: не удалось отправить заявку")
        return
    if dry:
        MYST_DRY.add((msg.chat.id, msg.message_id))
    timeout_s = int(my.get("timeout_min", 15)) * 60
    asyncio.create_task(mystic_watch(bot, msg, base, timeout_s))


async def mystic_loop(bot: Bot):
    """Каждые 20 сек: за 3 мин до времени X — зловещий знак, в X — заявка (знак при этом удаляется)."""
    msk = timezone(timedelta(hours=3))
    omen = None
    done_day = None
    omen_day = None
    while True:
        await asyncio.sleep(20)
        try:
            st = mystic_state()
            if not st.get("enabled", True):
                continue
            now = datetime.now(msk)
            hh, mm = (int(x) for x in st.get("time", "03:00").split(":"))
            target = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            cfg = CONFIGS.get(bot.id, {})
            if omen_day != now.date() and target - timedelta(minutes=3) <= now < target:
                omen_day = now.date()
                omen = await bot.send_message(cfg["admin_chat"], random.choice(MYSTIC_OMENS))
            if done_day != now.date() and target <= now < target + timedelta(minutes=5):
                done_day = now.date()
                if omen:
                    try:
                        await omen.delete()
                    except Exception:
                        pass
                    omen = None
                await mystic_fire(bot)
        except Exception:
            logging.exception("mystic_loop")


@dp.callback_query(F.data.startswith("myst:"))
async def mystic_press(call: CallbackQuery, bot: Bot):
    cfg = CONFIGS.get(bot.id, {})
    if not cfg.get("mystic") or call.message.chat.id != cfg["admin_chat"]:
        return await call.answer()
    key = ("myst", call.message.chat.id, call.message.message_id)
    if key in PROCESSED:
        return await call.answer("Эту заявку уже обработал другой админ", show_alert=True)
    PROCESSED.add(key)
    user = call.from_user
    name = user.full_name + (f" (@{user.username})" if user.username else "")
    dry = (call.message.chat.id, call.message.message_id) in MYST_DRY
    await call.answer()
    chat = cfg["admin_chat"]
    orig = (call.message.caption or call.message.text or "").split("\n\n👁")[0]

    if call.data == "myst:n":
        await mystic_edit(call.message, orig + "\n\n❌ Отклонено: " + name, None)
        return await mystic_type(bot, chat, [f"…{name.split()[0]} отказался.", "Хорошо.", "В этот раз."])
    if mystic_immune(cfg, user.id) and not dry:
        await mystic_edit(call.message, orig + "\n\n👁 " + name, None)
        return await mystic_type(bot, chat, [f"{name.split()[0]} нажал «Принять»…", "Тебя я трогать не стану.", "Пока что."])

    await mystic_edit(call.message, orig + "\n\n✅ Принято: " + name, None)
    steps = []
    if dry:
        steps = ["🧪 ТЕСТ — ничего не применено", "", f"{name} нажал «Принять»", "…и тут бы случилось вот что:"]
    else:
        records = WARNS.setdefault(str(bot.id), {})
        records[str(user.id)] = {"name": name, "count": MYSTIC_WARNS}
        save_warns()
        entries = BLACKLIST.setdefault(str(bot.id), [])
        if str(user.id) not in entries:
            entries.append(str(user.id))
            save_blacklist()
        try:
            await bot.promote_chat_member(cfg["channel"], user.id, **NO_RIGHTS)
        except Exception:
            logging.info("mystic: не снял с админки канала %s", user.id)
        steps = [zalgo(f"{name} принял(а) заявку.", 2), "…"]
    lines = steps + [f"⚠️ Варнов: {MYSTIC_WARNS}/{warn_limit(bot.id)}", "🚫 Чёрный список бота", "🔻 Снят(а) с админки канала"]
    await mystic_type(bot, chat, lines)
    kicked = True
    if not dry:
        try:
            await bot.ban_chat_member(chat, user.id)
            await asyncio.sleep(1)
            await bot.unban_chat_member(chat, user.id, only_if_banned=True)  # кик, не вечный бан
        except Exception:
            kicked = False
            logging.info("mystic: не смог кикнуть %s (Telegram не даёт банить чужих админов)", user.id)
        st = mystic_state()
        st["victims"].append({"id": user.id, "name": name, "ts": int(time.time())})
        mystic_save(st)
    final = ("☠️ Исключён(а) из группы" if kicked or dry else "☠️ Из группы не выгнать: Telegram не даёт боту кикнуть админа")
    await mystic_type(bot, chat, [final, "", zalgo("Мы же предупреждали.", 4)], 2.0)


def _myst_owner(cfg, message) -> bool:
    return bool(cfg.get("mystic")) and bool(message.from_user) and message.from_user.id in (cfg.get("owners") or [])


async def mystic_do_undo(message: Message, bot: Bot, cfg: dict):
    st = mystic_state()
    victims = st.get("victims", [])
    if not victims:
        return await message.reply("Откатывать некого.")
    lines = []
    for v in victims:
        uid = str(v["id"])
        WARNS.get(str(bot.id), {}).pop(uid, None)
        ent = BLACKLIST.get(str(bot.id), [])
        if uid in ent:
            ent.remove(uid)
        try:
            await bot.unban_chat_member(cfg["admin_chat"], int(uid), only_if_banned=True)
        except Exception:
            pass
        try:
            await bot.promote_chat_member(cfg["channel"], int(uid), **ADMIN_RIGHTS)
            ok = " · админка канала возвращена"
        except Exception:
            ok = " · админку канала верни вручную (/регадмин)"
        lines.append(f"• {v['name']}{ok}")
    save_warns()
    save_blacklist()
    st["victims"] = []
    mystic_save(st)
    await message.reply("✅ Всё откатил: варны сняты, чёрный список очищен, бан в группе снят "
                        "(зайти можно по ссылке-приглашению).\n" + "\n".join(lines))


@dp.message(Command("mystic"))
async def mystic_cmd(message: Message, command: CommandObject, bot: Bot):
    cfg = CONFIGS.get(bot.id, {})
    if not _myst_owner(cfg, message):
        return
    parts = (command.args or "").strip().lower().split()
    arg = parts[0] if parts else ""
    st = mystic_state()
    if arg in ("off", "выкл"):
        st["enabled"] = False
        mystic_save(st)
        return await message.reply("😴 Мистик-режим выключен.")
    if arg in ("on", "вкл"):
        st["enabled"] = True
        mystic_save(st)
        return await message.reply(f"🌙 Мистик-режим включён: каждую ночь в {st['time']} МСК.")
    if arg == "time" and len(parts) > 1 and re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", parts[1]):
        h_, m_ = parts[1].split(":")
        st["time"] = f"{int(h_):02d}:{m_}"
        mystic_save(st)
        return await message.reply(f"🕯 Время явления: {st['time']} МСК.")
    if arg == "test":  # безопасная проверка: всё как по-настоящему, но ничего не применяется
        await message.reply("🧪 Тест: заявка уйдёт в админ-группу, но наказаний не будет.")
        return await mystic_fire(bot, dry=True)
    if arg == "live":  # реальная заявка прямо сейчас
        return await mystic_fire(bot, dry=False)
    if arg == "who":
        v = st["victims"]
        return await message.reply("☠️ Жертвы:\n" + "\n".join(f"• {x['name']}" for x in v) if v else "Пока никто не попался.")
    if arg == "undo":
        return await mystic_do_undo(message, bot, cfg)
    await message.reply(
        f"🌙 Мистик-режим: {'вкл' if st['enabled'] else 'выкл'} · время {st['time']} МСК · ночей: {st['nights']} · жертв: {len(st['victims'])}\n\n"
        "/mystic test — проверка БЕЗ наказаний\n/mystic live — настоящая заявка сейчас\n"
        "/mystic time 03:00 — время\n/mystic on | off\n/mystic who — кто попался\n/mystic undo — вернуть всем всё")


@dp.message(Command("mystic_undo"))
async def mystic_undo(message: Message, bot: Bot):
    cfg = CONFIGS.get(bot.id, {})
    if _myst_owner(cfg, message):
        await mystic_do_undo(message, bot, cfg)


async def tftm_promo_loop(bot: Bot):
    """Периодически публикует напоминание о боте в канале TFTM 5vs5."""
    promo_text = "Наш бот - @tmabot27_bot✅\nПринимаем заявки❗️"
    while True:
        await asyncio.sleep(random.randint(10 * 60, 15 * 60))
        try:
            cfg = CONFIGS.get(bot.id, {})
            channel = cfg.get("channel") or "@tftm5vs5"
            await bot.send_message(channel, promo_text)
            logging.info("Рекламное сообщение опубликовано в %s", channel)
        except Exception:
            logging.exception("Не удалось опубликовать рекламное сообщение TFTM")


# ===================== STANDOFF 2: СТАТИСТИКА ИГРОКОВ =====================
# Режимы Standoff 2: 5×5 (рейтинг), 2×2 (напарники), 1×1 (дуэли), соревновательный (соревы), союзники.
# Функционал как у «Обычного TM»: база игроков, результаты матчей, таблица, статистика за день и за всё время.
SO2_STATS_FILE = "/data/so2_player_stats.json" if os.path.isdir("/data") else "so2_player_stats.json"
SO2_MODES = {"5x5": "рейтинг 5×5", "2x2": "напарники 2×2", "1x1": "дуэли 1×1",
             "comp": "соревы (соревновательный)", "allies": "союзники"}
SO2_HINT_RE = re.compile(r"\d+\s*[:\-–]\s*\d+|побед|проигр|mmr|к/д|k/d|убий|смерт|ассист|ранг", re.I)
SO2_IMPORT_FILE = "so2_import.txt"   # не используется как файл, но имя для подсказки
SO2_LOCK = asyncio.Lock()
SO2_WAIT = {}   # (bot_id, user_id) -> время: ждём таблицу базы следующим сообщением


def _so2_load() -> dict:
    st = load_json(SO2_STATS_FILE)
    st.setdefault("players", {})  # ключ (lower) -> {"name", "rank", по режимам и итоги}
    st.setdefault("matches", {})
    return st


def so2_row(name: str) -> dict:
    row = {"name": name, "rank": "", "matches": 0, "wins": 0, "losses": 0,
           "kills": 0, "deaths": 0, "assists": 0, "mmr": 0}
    row["modes"] = {m: {"matches": 0, "wins": 0, "losses": 0, "kills": 0, "deaths": 0, "assists": 0, "mmr": 0}
                    for m in SO2_MODES}
    return row


def so2_find(st: dict, nick: str):
    """Игрок по нику: точное совпадение (без @), иначе единственный похожий."""
    n = str(nick or "").strip().lower().lstrip("@")
    if not n:
        return None
    if n in st["players"]:
        return n
    hits = [k for k, row in st["players"].items() if tm_similar_nicks(row.get("name") or k, nick)]
    return hits[0] if len(hits) == 1 else None


def so2_apply_match(st: dict, nick: str, mode: str, win: bool, mmr: int, kills: int, deaths: int, assists: int):
    """Записывает матч Standoff 2: итоги, победы/поражения, K/D, режим и MMR."""
    key = so2_find(st, nick) or nick.lower().lstrip("@")
    row = st["players"].setdefault(key, so2_row(nick))
    if nick:
        row["name"] = row.get("name") or nick
    if mode in SO2_MODES:
        row["mode"] = mode
    row["matches"] += 1
    row["kills"] += max(0, kills)
    row["deaths"] += max(0, deaths)
    row["assists"] += max(0, assists)
    row["wins"] += 1 if win else 0
    row["losses"] += 0 if win else 1
    row["mmr"] += mmr
    if mode in SO2_MODES:
        mrow = row["modes"][mode]
        mrow["matches"] += 1
        mrow["kills"] += max(0, kills)
        mrow["deaths"] += max(0, deaths)
        mrow["assists"] += max(0, assists)
        mrow["wins"] += 1 if win else 0
        mrow["losses"] += 0 if win else 1
        mrow["mmr"] += mmr


def so2_ratio(kills: int, deaths: int) -> float:
    return round(kills / deaths, 2) if deaths else float(kills)


def so2_stats_page(sort: str = "mmr", mode: str = "", page: int = 0):
    """Таблица игроков Standoff 2: сортировка mmr, kd, wins, winrate, matches; можно по режиму."""
    st = _so2_load()
    rows = []
    for row in st["players"].values():
        data = row.get("modes", {}).get(mode) or row if mode else row
        matches = data.get("matches", 0)
        kills, deaths = data.get("kills", 0), data.get("deaths", 0)
        wins = data.get("wins", 0)
        rows.append({
            "name": row.get("name") or "?",
            "rank": row.get("rank") or "",
            "matches": matches, "wins": wins, "losses": data.get("losses", 0),
            "kd": so2_ratio(kills, deaths), "mmr": data.get("mmr", 0),
            "winrate": round(wins * 100 / matches) if matches else 0,
        })
    if not rows:
        return ("🎯 Статистика Standoff 2 пока пуста.\n\n"
                "1) Пришлите базу: /so2import (или следующим сообщением) и таблицу\n"
                "ИГРОК РАНГ MMR К/Д ПОБЕДЫ ПОРАЖЕНИЯ МАТЧИ\n"
                "2) Результаты матчей пишите в канал или группу лиги, можно скриншотом.\n"
                "Например: «Ник | 5x5 | победа 8:6 | MMR +45 | К/Д 15/9 | ассисты 4»"), None
    keys = {"mmr": ("mmr", "kd"), "kd": ("kd", "mmr"), "wins": ("wins", "kd"),
            "winrate": ("winrate", "kd"), "matches": ("matches", "kd")}
    first, second = keys.get(sort, keys["mmr"])
    rows.sort(key=lambda r: (-r[first], -r[second], r["name"].lower()))
    per = 15
    pages = max(1, (len(rows) + per - 1) // per)
    page = min(max(page, 0), pages - 1)
    chunk = rows[page * per:(page + 1) * per]
    head = f"{'#':>2} {'ИГРОК':<13} {'РАНГ':<8} {'MMR':>5} {'К/Д':>5} {'В':>3} {'П':>3} {'%':>4} {'М':>3}"
    body = [f"{page * per + i:>2} {html.escape(r['name'][:13]):<13} {html.escape(str(r['rank'])[:8]):<8} "
            f"{r['mmr']:>5} {r['kd']:>5.2f} {r['wins']:>3} {r['losses']:>3} {r['winrate']:>3}% {r['matches']:>3}"
            for i, r in enumerate(chunk, 1)]
    title = f"🎯 Standoff 2 · {SO2_MODES.get(mode, 'все режимы')} · по {sort} · стр. {page + 1}/{pages}"
    nav = [InlineKeyboardButton(text="⬅️", callback_data=f"so2:{sort}:{mode}:{page - 1}")] if page > 0 else []
    if page < pages - 1:
        nav.append(InlineKeyboardButton(text="➡️", callback_data=f"so2:{sort}:{mode}:{page + 1}"))
    sorts = [InlineKeyboardButton(text=t, callback_data=f"so2:{k}:{mode}:0")
             for k, t in (("mmr", "MMR"), ("kd", "К/Д"), ("wins", "Победы"), ("winrate", "%"), ("matches", "Матчи"))]
    modes = [InlineKeyboardButton(text=t, callback_data=f"so2:{sort}:{k}:0")
             for k, t in (("", "Все"),) + tuple((k, SO2_MODES[k]) for k in ("5x5", "2x2", "1x1", "comp", "allies"))]
    kb = InlineKeyboardMarkup(inline_keyboard=[sorts, modes] + ([nav] if nav else []))
    return title + "\n\n<pre>" + "\n".join([head] + body) + "</pre>", kb


async def so2_ai(prompt: str, image_b64: str = ""):
    """ИИ по Standoff 2: результат матча или таблица базы. dict или None. Выключен: /ai off — None."""
    if not tm_ai_on():
        return None
    import aiohttp
    content = ([{"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
               if image_b64 else prompt)
    body = {"model": TM_AI_MODEL, "temperature": 0, "max_tokens": 900, "messages": [{"role": "user", "content": content}]}
    for attempt in range(2):
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as sess:
                async with sess.post(TM_AI_URL, json=body, headers={"Authorization": f"Bearer {TM_AI_KEY}"}) as r:
                    data = await r.json(content_type=None)
            out = data["choices"][0]["message"]["content"] or ""
            a, b = out.find("{"), out.rfind("}")
            obj = json.loads(out[a:b + 1])
            if isinstance(obj, dict):
                return obj
        except Exception:
            logging.warning("ИИ Standoff 2 не ответил (попытка %s)", attempt + 1, exc_info=True)
        await asyncio.sleep(2)
    return None


def _so2_int(v, lo=0, hi=100000):
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


async def so2_result_message(bot: Bot, text: str, image: str = ""):
    """Результат матча Standoff 2 из канала/группы или скриншота -> проверка -> запись в статистику."""
    if not tm_ai_on(bot.id):
        return
    st = _so2_load()
    names = [row.get("name") or k for k, row in list(st["players"].items())[:150]]
    prompt = (
        "Ты разбираешь результат матча Standoff 2 по тексту и скриншоту (статистика игрока).\n"
        "Игроки в базе: " + json.dumps(names, ensure_ascii=False) + "\n"
        "Режимы: 5x5 — рейтинг 5 на 5, 2x2 — напарники, 1x1 — дуэль, comp — соревновательный (соревы),"
        " allies — союзники.\n"
        "Текст: " + json.dumps((text or "(скриншот)")[:2000], ensure_ascii=False) + "\n"
        'Ответь ТОЛЬКО JSON: {"about_match": true, "name": "ник", "mode": "5x5|2x2|1x1|comp|allies",'
        ' "win": true, "score": "8:6", "mmr": 45, "kills": 15, "deaths": 9, "assists": 4, "confidence": 0..1}.\n'
        "name — ник ровно как в базе (если он там есть). win — победа этого игрока. mmr — изменение MMR (+/-)."
        " Чего нет в тексте или на фото — null. Если это не результат матча — about_match: false."
        " Если не уверен — confidence ниже 0.8."
    )
    obj = await so2_ai(prompt, image)
    if not obj or not obj.get("about_match") or float(obj.get("confidence") or 0) < 0.8:
        return
    mode = str(obj.get("mode") or "5x5")
    win = obj.get("win")
    nick = str(obj.get("name") or "").strip()
    if mode not in SO2_MODES or not nick or not isinstance(win, bool):
        return
    mmr = _so2_int(obj.get("mmr"), -1000, 1000) or 0
    kills = _so2_int(obj.get("kills"), 0, 200) or 0
    deaths = _so2_int(obj.get("deaths"), 0, 200) or 0
    assists = _so2_int(obj.get("assists"), 0, 200) or 0
    async with SO2_LOCK:
        st = _so2_load()
        so2_apply_match(st, nick, mode, win, mmr, kills, deaths, assists)
        atomic_dump(SO2_STATS_FILE, st)
        row = st["players"][so2_find(st, nick) or nick.lower()]
    score = obj.get("score") or "—"
    await bot.send_message(CONFIGS[bot.id]["admin_chat"],
                            f"🎯 Standoff 2: {win and 'победа' or 'поражение'} {score} · {SO2_MODES[mode]}\n"
                            f"⚔️ {row.get('name')}: MMR {'+' if mmr >= 0 else ''}{mmr}, "
                            f"К/Д {row['kills']}/{row['deaths']}, матчи {row['matches']} "
                            f"({row['wins']}В/{row['losses']}П)")


async def so2_import_rows(message: Message, bot: Bot, text: str):
    """База Standoff 2: ИГРОК РАНГ MMR К/Д ПОБЕДЫ ПОРАЖЕНИЯ МАТЧИ (ИИ разбирает всю таблицу сразу)."""
    prompt = (
        "Ты разбираешь таблицу игроков Standoff 2 (профили So2Stats или подобные).\n"
        "Верни ТОЛЬКО JSON: {\"players\": [{\"name\": \"ник\", \"rank\": \"ранг\", \"mmr\": 0, \"kd\": 0.0,"
        " \"wins\": 0, \"losses\": 0, \"matches\": 0}], \"confidence\": 0..1}.\n"
        "name — ник или UID как в строке. rank — звание (Bronze 1…The Legend), если есть."
        " mmr, wins, losses, matches — числа. kd — К/Д (например 1.24). Чего нет — null."
        " Если это не таблица игроков — confidence ниже 0.8.\n"
        "Таблица:\n" + json.dumps((text or "")[:4000], ensure_ascii=False)
    )
    obj = await so2_ai(prompt)
    if not obj or float(obj.get("confidence") or 0) < 0.8 or not isinstance(obj.get("players"), list):
        return await message.answer("⚠️ Не понял таблицу. Пришлите строки: ИГРОК РАНГ MMR К/Д ПОБЕДЫ ПОРАЖЕНИЯ МАТЧИ")
    async with SO2_LOCK:
        st = _so2_load()
        added = 0
        for item in obj["players"]:
            nick = str((item or {}).get("name") or "").strip()
            if not nick:
                continue
            key = so2_find(st, nick) or nick.lower().lstrip("@")
            row = st["players"].setdefault(key, so2_row(nick))
            row["name"] = row.get("name") or nick
            if (item.get("rank") or "").strip():
                row["rank"] = str(item["rank"]).strip()
            for field in ("mmr", "wins", "losses", "matches"):
                num = _so2_int(item.get(field), 0, 1000000)
                if num is not None:
                    row[field] = num
            try:
                kd = float(item.get("kd"))
                if 0 <= kd <= 100:
                    row["kd"] = round(kd, 2)
            except (TypeError, ValueError):
                pass
            added += 1
        atomic_dump(SO2_STATS_FILE, st)
    await message.answer(f"✅ База Standoff 2 загружена: игроков {added}. Таблица: /so2players")


def _so2_spawn(bot: Bot, m: Message):
    try:
        link = m.get_url() or ""
    except Exception:
        link = ""

    async def run():
        image = await _tm_photo_b64(bot, m)
        await so2_result_message(bot, m.text or m.caption or "", image)

    _TM_TASKS.add(asyncio.create_task(run()))


def _so2_chat_ok(bot: Bot, m: Message) -> bool:
    cfg = CONFIGS.get(bot.id, {})
    return (bool(cfg.get("so2_stats")) and not (m.from_user and m.from_user.is_bot)
            and m.chat.type in ("group", "supergroup", "channel")
            and (bool(m.photo) or not (m.text or "").startswith("/"))
            and (m.chat.type == "channel" or bool(m.photo) or bool(SO2_HINT_RE.search(m.text or ""))))


class So2StatsMiddleware(BaseMiddleware):
    """Считает результаты Standoff 2 из групп и каналов, где бот админ (по флагу so2_stats)."""
    async def __call__(self, handler, event, data):
        try:
            bot = data.get("bot")
            if bot is not None and isinstance(event, Message) and _so2_chat_ok(bot, event):
                _so2_spawn(bot, event)
        except Exception:
            logging.exception("Standoff 2: ошибка в middleware")
        return await handler(event, data)


dp.message.outer_middleware(So2StatsMiddleware())


@dp.channel_post()
async def so2_channel_post(m: Message, bot: Bot):
    if _so2_chat_ok(bot, m):
        _so2_spawn(bot, m)


@dp.edited_channel_post()
async def so2_channel_edit(m: Message, bot: Bot):
    if _so2_chat_ok(bot, m):
        _so2_spawn(bot, m)


async def so2_import_or_command(message: Message, bot: Bot, text: str = ""):
    if text.strip():
        return await so2_import_rows(message, bot, text)
    SO2_WAIT[(bot.id, message.from_user.id)] = time.monotonic()
    await message.answer("📥 Пришлите таблицу базы Standoff 2 следующим сообщением:\n"
                          "ИГРОК РАНГ MMR К/Д ПОБЕДЫ ПОРАЖЕНИЯ МАТЧИ\n"
                          "например: cbaga_077 Gold 2 1300 1.24 122 99 221")


@dp.message(Command("so2import"), F.chat.type == "private")
async def so2_import_cmd(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    text = command.args or (message.reply_to_message.text if message.reply_to_message else "") or ""
    await so2_import_or_command(message, bot, text)


@dp.message(F.chat.type == "private", ~F.text.startswith("/"))
async def so2_import_next(message: Message, bot: Bot):
    key = (bot.id, message.from_user.id)
    when = SO2_WAIT.pop(key, 0)
    if not when or time.monotonic() - when > 300:
        raise SkipHandler()
    await so2_import_or_command(message, bot, message.text or "")


@dp.message(Command("so2players"), F.chat.type == "private")
async def so2_players_cmd(message: Message, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return
    text, kb = so2_stats_page()
    await message.answer(text, parse_mode="HTML", reply_markup=kb)


@dp.callback_query(F.data.startswith("so2:"))
async def so2_players_page(call: CallbackQuery, bot: Bot):
    _, sort, mode, page = call.data.split(":")
    text, kb = so2_stats_page(sort, mode, int(page or 0))
    await call.answer()
    await safe_edit(call.message, text, parse_mode="HTML", reply_markup=kb)


@dp.message(Command("so2del"), F.chat.type == "private")
async def so2_del_cmd(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    async with SO2_LOCK:
        st = _so2_load()
        key = so2_find(st, command.args or "")
        if not key:
            return await message.answer("Не нашёл игрока. Таблица: /so2players")
        row = st["players"].pop(key)
        atomic_dump(SO2_STATS_FILE, st)
    await message.answer(f"🗑 {row.get('name')} удалён из статистики Standoff 2.")


@dp.message(Command("so2reset"), F.chat.type == "private")
async def so2_reset_cmd(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Только владелец бота.")
    if (command.args or "").strip().lower() != "да":
        return await message.answer("⚠️ Это сотрёт базу и матчи Standoff 2. Для подтверждения: /so2reset да")
    async with SO2_LOCK:
        atomic_dump(SO2_STATS_FILE, {"players": {}, "matches": {}})
    await message.answer("🧹 Статистика Standoff 2 стёрта полностью.")


# ===================== АВТО-УДАЛЕНИЕ ОПАСНЫХ СООБЩЕНИЙ (ДЕФ) =====================
# Бот-админ в группе читает сообщения и скриншоты, спрашивает ИИ и удаляет то, за что
# могут снести чат или бота: 18+, наркотики, насилие, угрозы, скам, фишинг, слив личных
# данных, продажа аккаунтов/читов. Включено у ботов с "commands": True и "autodef" не False.
# Выключить: /def off, включить: /def on, проверка без удаления: /deftest текст, журнал: /deflog.
DEF_FILE = "/data/defender.json" if os.path.isdir("/data") else "defender.json"
DEF_STATE = load_json(DEF_FILE)   # {"off": [id ботов], "log": [...], "admins": {чат: {id: время}}}
DEF_MIN_CONF = 0.85
DEF_TEXT_MAX = 1500
DEF_QUEUE = None
DEF_WORKER = None

def def_prompt(text: str) -> str:
    """Запрос к ИИ по одному сообщению (текст и, если есть, скриншот)."""
    return (
        "Ты модератор Telegram-чата. Проверь сообщение (текст, а если есть — картинку) и реши, "
        "сочтут ли его нарушением, за которое Telegram или администрация удалят сообщение или заблокируют человека.\n"
        "Нарушения: порнография и 18+ (в том числе «18+», «порно», интим-услуги, ссылки на такое), "
        "сексуализация детей, наркотики и их продажа, продажа оружия и взрывчатки, угрозы и призывы к насилию, "
        "травля, мошенничество и скам (выигрыши, крипто-разводы, «переведи и получи», фишинг), вредоносные ссылки, "
        "слив личных данных (докс, чужие номера, адреса, паспорта), продажа аккаунтов, читов и взломов, "
        "экстремизм, шок-контент и расчленёнка.\n"
        "НЕ нарушение: обычные шутки, спорт, футбол, трансферы и заявки игроков Standoff/FC, игры, "
        "ругань без угроз, реклама своих услуг и каналов без запрещённого.\n"
        "Текст: " + json.dumps((text or "")[:DEF_TEXT_MAX], ensure_ascii=False) + "\n"
        'Ответь ТОЛЬКО JSON: {"violation": true|false, "reason": "кратко на русском", "confidence": 0..1}. '
        "Сомневаешься — violation: false и уверенность ниже 0.85."
    )


def autodef_on(bot_id: int) -> bool:
    cfg = CONFIGS.get(bot_id, {})
    if bot_id in DEF_STATE.get("off", []):
        return False
    return bool(cfg.get("autodef", cfg.get("commands", False)))


async def def_ai(text: str, image_b64: str = ""):
    """ИИ: нарушение или нет. dict или None (ИИ выключен/не ответил)."""
    if not tm_ai_on():
        return None
    import aiohttp
    prompt = def_prompt(text)
    content = ([{"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image_b64}}]
               if image_b64 else prompt)
    body = {"model": TM_AI_MODEL, "temperature": 0, "max_tokens": 300,
            "messages": [{"role": "user", "content": content}]}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as sess:
            async with sess.post(TM_AI_URL, json=body, headers={"Authorization": f"Bearer {TM_AI_KEY}"}) as r:
                data = await r.json(content_type=None)
        if not isinstance(data, dict) or not data.get("choices"):
            logging.warning("Деф: ИИ ответил без choices: %s", str(data)[:300])
            return None
        out = data["choices"][0]["message"]["content"] or ""
        a, b = out.find("{"), out.rfind("}")
        obj = json.loads(out[a:b + 1])
        return obj if isinstance(obj, dict) else None
    except Exception:
        logging.warning("Деф: ИИ не ответил", exc_info=True)
        return None


async def _def_is_admin(bot: Bot, chat_id: int, uid: int) -> bool:
    admins = DEF_STATE.setdefault("admins", {}).setdefault(str(chat_id), {})
    if str(uid) in admins and admins[str(uid)] > time.time():
        return True
    try:
        cm = await bot.get_chat_member(chat_id, uid)
    except Exception:
        return False
    if cm.status in ("administrator", "creator"):
        admins[str(uid)] = time.time() + 600
        return True
    return False


async def def_check_message(bot: Bot, m: Message):
    """Проверка одного сообщения: ИИ сказал «нарушение» с уверенностью — удаляем и пишем в журнал."""
    if not autodef_on(bot.id) or (m.from_user is not None and m.from_user.is_bot):
        return
    if (m.text or "").startswith("/"):
        return
    text = (m.text or m.caption or "").strip()
    image = await _tm_photo_b64(bot, m) if m.photo else ""
    if not text and not image:
        return
    if m.chat.type != "channel" and m.from_user is not None:
        if await _def_is_admin(bot, m.chat.id, m.from_user.id):
            return              # админов чата не трогаем
    obj = await def_ai(text, image)
    if not obj or not obj.get("violation") or float(obj.get("confidence") or 0) < DEF_MIN_CONF:
        return
    reason = str(obj.get("reason") or "запрещённое содержание")[:200]
    try:
        await bot.delete_message(m.chat.id, m.message_id)
    except Exception as e:
        logging.warning("Деф: не удалось удалить сообщение: %s", str(e)[:200])
        return
    author = m.from_user.full_name if m.from_user else (
        m.sender_chat.title if m.sender_chat else "канал")
    author_id = m.from_user.id if m.from_user else (m.sender_chat.id if m.sender_chat else 0)
    entry = {"chat": m.chat.id, "user": author_id, "name": author,
             "reason": reason, "text": text[:200], "photo": bool(m.photo), "t": int(time.time())}
    DEF_STATE.setdefault("log", []).append(entry)
    DEF_STATE["log"] = DEF_STATE["log"][-200:]
    try:
        atomic_dump(DEF_FILE, DEF_STATE)
    except Exception:
        logging.exception("Деф: не удалось сохранить журнал")
    if m.chat.type != "channel":
        try:
            await bot.send_message(m.chat.id, f"🚫 Сообщение удалено: {reason}")
        except Exception:
            pass
    try:
        await bot.send_message(CONFIGS[bot.id]["admin_chat"],
                                f"🚫 Деф удалил сообщение в {m.chat.title or m.chat.id}\n"
                                f"От: {author} ({author_id})\nПричина: {reason}\n"
                                f"Текст: {(text or '(фото)')[:300]}")
    except Exception:
        logging.warning("Деф: не удалось сообщить в группу админов")


async def _def_worker():
    while True:
        bot, m = await DEF_QUEUE.get()
        try:
            await def_check_message(bot, m)
        except Exception:
            logging.exception("Деф: ошибка проверки сообщения")
        finally:
            DEF_QUEUE.task_done()
        await asyncio.sleep(1.5)      # не частим запросы к ИИ


def _def_spawn(bot: Bot, m: Message):
    global DEF_QUEUE, DEF_WORKER
    if DEF_QUEUE is None:
        DEF_QUEUE = asyncio.Queue()
    DEF_QUEUE.put_nowait((bot, m))
    if DEF_WORKER is None or DEF_WORKER.done():
        DEF_WORKER = asyncio.create_task(_def_worker())


class AutoDefMiddleware(BaseMiddleware):
    """Все сообщения групп, супергрупп и посты каналов (кроме своих и админов чата) уходят на проверку ИИ."""
    async def __call__(self, handler, event, data):
        try:
            bot = data.get("bot")
            if (bot is not None and isinstance(event, Message)
                    and event.chat.type in ("group", "supergroup", "channel") and autodef_on(bot.id)
                    and not (event.from_user and event.from_user.is_bot)
                    and not (event.sender_chat and event.sender_chat.id == bot.id)):
                _def_spawn(bot, event)
        except Exception:
            logging.exception("Деф: ошибка в middleware")
        return await handler(event, data)


dp.message.outer_middleware(AutoDefMiddleware())
dp.channel_post.outer_middleware(AutoDefMiddleware())
dp.edited_channel_post.outer_middleware(AutoDefMiddleware())
dp.edited_message.outer_middleware(AutoDefMiddleware())


@dp.message(Command("def"), F.chat.type == "private")
async def def_toggle_cmd(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return await message.answer("⛔ Команда доступна только владельцу бота.")
    arg = (command.args or "").strip().lower()
    off = [b for b in DEF_STATE.get("off", []) if b != bot.id]
    if arg in ("off", "выкл", "0"):
        off.append(bot.id)
        DEF_STATE["off"] = off
        atomic_dump(DEF_FILE, DEF_STATE)
        return await message.answer("⛔ Деф выключен: сообщения не проверяются. Включить: /def on")
    if arg in ("on", "вкл", "1"):
        DEF_STATE["off"] = off
        atomic_dump(DEF_FILE, DEF_STATE)
        return await message.answer("✅ Деф включён: ИИ проверяет сообщения в группах, где бот админ, и удаляет опасные.")
    await message.answer(
        f"🛡 Деф: {'включён' if autodef_on(bot.id) else 'выключен'} · ИИ: {'вкл' if tm_ai_on() else 'выкл'}\n"
        "Порог уверенности: " + str(DEF_MIN_CONF) + "\n"
        "Включить/выключить: /def on, /def off\n"
        "Проверка текста без удаления: /deftest текст\n"
        "Журнал удалений: /deflog\n\n"
        "Бот должен быть админом группы с правом «Удаление сообщений»."
    )


@dp.message(Command("deftest"), F.chat.type == "private")
async def def_test_cmd(message: Message, command: CommandObject, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return
    text = (command.args or "").strip()
    if not text:
        return await message.answer("Использование: /deftest текст (бот проверит и ничего не удалит)")
    obj = await def_ai(text)
    if not obj:
        return await message.answer("ИИ не ответил или выключен (/ai).")
    verdict = "🚫 нарушение" if obj.get("violation") else "✅ нормально"
    await message.answer(f"Деф-проверка: {verdict}\nПричина: {obj.get('reason') or '—'}\n"
                          f"Уверенность: {float(obj.get('confidence') or 0):.2f} (порог {DEF_MIN_CONF})")


@dp.message(Command("deflog"), F.chat.type == "private")
async def def_log_cmd(message: Message, bot: Bot):
    if not is_bot_owner(bot, message.from_user.id):
        return
    log = DEF_STATE.get("log", [])[-15:]
    if not log:
        return await message.answer("Журнал деф-удалений пока пуст.")
    lines = []
    for e in log:
        when = datetime.fromtimestamp(e.get("t", 0), MSK).strftime("%d.%m %H:%M")
        lines.append(f"{when} · {e.get('name')} · {e.get('reason')} · {(e.get('text') or '(фото)')[:80]}")
    await message.answer("🛡 Последние удаления деф:\n\n" + "\n".join(lines))


async def main():
    logging.basicConfig(level=logging.INFO)
    bots = []
    for c in BOT_LIST:
        if ":" not in c["token"]:
            continue
        b = Bot(c["token"])
        ok = None
        for attempt in range(4):  # сеть может моргнуть при старте — пробуем несколько раз
            try:
                await b.get_me()
                ok = True
                break
            except TelegramUnauthorizedError:
                ok = False  # токен отозван или неверный
                break
            except Exception:
                await asyncio.sleep(2 * (attempt + 1))
        if ok is False:
            logging.error("!!! ТОКЕН НЕ РАБОТАЕТ (Unauthorized): %s — бот пропущен, остальные запускаются. "
                          "Перевыпусти токен в @BotFather и поправь его в конфиге.", c["name"])
            await b.session.close()
            continue
        bots.append(b)
    dp.message.outer_middleware(UserTrackMiddleware())
    dp.callback_query.outer_middleware(UserTrackMiddleware())
    for b in bots:
        if CONFIGS.get(b.id, {}).get("colored_buttons"):
            b.session.middleware(ColorButtonsMiddleware())
    # Автопубликация рекламы только для бота TFTM 5vs5: случайный интервал 10–15 минут.
    for b in bots:
        # реклама «Наш бот… Принимаем заявки» отключена; вернуть: добавить в конфиг бота "promo": True
        if CONFIGS.get(b.id, {}).get("promo"):
            asyncio.create_task(tftm_promo_loop(b))
        if CONFIGS.get(b.id, {}).get("mystic"):
            asyncio.create_task(mystic_loop(b))
    logging.info("=== VERSION 27 NO-PROMO === запускаю ботов: %s", [c["name"] for c in BOT_LIST if ":" in c["token"]])
    # База данных создаётся при старте (таблицы появятся, даже если база была пустой)
    if db is not None:
        try:
            await db.run(db.init_db)
        except Exception:
            logging.exception("Не удалось инициализировать базу данных")
    scheduler_task = asyncio.create_task(scheduler(bots))
    # Боты лиг — встроены в этот файл (LEAGUE_SRC), у каждого свой диспетчер и свои данные
    import types

    def _start_league(name, tag, token, channel, admin_chat, owners, data_file, images, defaults=None):
        try:
            league = types.ModuleType("league_" + name)
            exec(compile(LEAGUE_SRC, "league_" + name, "exec"), league.__dict__)
            league.TOKEN, league.LEAGUE_TAG = token, tag
            league.CHANNEL_USERNAME, league.ADMIN_CHAT, league.OWNERS = channel, admin_chat, owners
            league.DATA_FILE = ("/data/" if os.path.isdir("/data") else "") + data_file
            if isinstance(images, dict):
                league.IMG_OTPIS_B64 = images.get("otpis", "")
                league.IMG_TP_B64 = images.get("tp", "")
                league.IMG_RASPIS_B64 = images.get("raspis", "")
            elif images:
                league.IMG_OTPIS_B64, league.IMG_TP_B64 = LEAGUE_IMG_OTPIS, LEAGUE_IMG_TP
            for k, v in (defaults or {}).items():      # настройки по умолчанию (не затирают то, что уже выставлено командами)
                league._load().setdefault(k, v)
            league._save()

            async def _run():
                try:
                    await league.run()
                except Exception:
                    logging.exception("Бот лиги %s остановился", name)
            return asyncio.create_task(_run())
        except Exception:
            logging.exception("Бот лиги %s не запущен", name)

    league_tasks = [
        _start_league("tftm", "ЛК", "9063437324:AAFTyo9gzNDQmjcZERho28bSNtH9GnrCNCg", "tftm5vs5",
                      -1004299373882, [8013705246, SUPER_ADMIN], "league.json", True),
        # Лига «fm»: формат 📌 рассписание, без подтверждений админов, после отписей спрашивает ник у хозяина матча
        _start_league("fm", "FM", "9197679631:AAGGfz1j_OOrDqkoJa6ZRD7xfSnFXL7jLSE", "tmsf26",
                      -1004436512555, [8104186656, SUPER_ADMIN], "league_fm.json", LEAGUE_FM_IMG,
                      {"style": "fm", "nickflow": True, "confirm": False}),
    ]

    # APL: тот же бот и как TM (меню, заявки), и как лига. Лига обрабатывает свои апдейты первой,
    # всё остальное уходит в обычные обработчики TM.
    try:
        from aiogram.dispatcher.event.bases import UNHANDLED
        apl_token = "9012300397:AAGKLXEdykKERJxeEjGml_o4F2zS6MYf5jg"
        apl_bot = next(b for b in bots if b.id == int(apl_token.split(":")[0]))
        apl = types.ModuleType("league_apl")
        exec(compile(LEAGUE_SRC, "league_apl", "exec"), apl.__dict__)
        apl.TOKEN, apl.LEAGUE_TAG = apl_token, "APL"
        apl.CHANNEL_USERNAME, apl.ADMIN_CHAT, apl.OWNERS = "aplfut4", -1003543119394, [5934922610, SUPER_ADMIN]
        apl.DATA_FILE = ("/data/" if os.path.isdir("/data") else "") + "league_apl.json"
        apl.SHARED = True

        class LeagueForward(BaseMiddleware):
            async def __call__(self, handler, event, data):
                bot = data.get("bot")
                if bot is not None and bot.id == apl_bot.id:
                    try:
                        res = await apl.dp.feed_update(bot, event)
                        if res is not UNHANDLED:
                            return res
                    except Exception:
                        # лига сломалась на этом апдейте — обычное меню TM всё равно должно работать
                        logging.exception("ошибка в лиге APL")
                return await handler(event, data)

        dp.update.outer_middleware(LeagueForward())

        async def _apl_sched():
            try:
                await apl.scheduler(apl_bot)
            except Exception:
                logging.exception("планировщик лиги APL остановился")
        league_tasks.append(asyncio.create_task(_apl_sched()))
    except Exception:
        logging.exception("Лига APL не подключена")
    used = set(dp.resolve_used_update_types()) | {"message", "callback_query", "channel_post", "edited_channel_post"}
    await dp.start_polling(*bots, allowed_updates=sorted(used))


if __name__ == "__main__":
    asyncio.run(main())
