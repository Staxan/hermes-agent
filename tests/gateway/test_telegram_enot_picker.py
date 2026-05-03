"""Tests for Telegram ENOT picker button."""

import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

_repo = str(Path(__file__).resolve().parents[2])
if _repo not in sys.path:
    sys.path.insert(0, _repo)


def _ensure_telegram_mock():
    if "telegram" in sys.modules and hasattr(sys.modules["telegram"], "__file__"):
        return

    mod = MagicMock()
    mod.ext.ContextTypes.DEFAULT_TYPE = type(None)
    mod.constants.ParseMode.MARKDOWN = "Markdown"
    mod.constants.ParseMode.MARKDOWN_V2 = "MarkdownV2"
    mod.constants.ParseMode.HTML = "HTML"
    mod.constants.ChatType.PRIVATE = "private"
    mod.constants.ChatType.GROUP = "group"
    mod.constants.ChatType.SUPERGROUP = "supergroup"
    mod.constants.ChatType.CHANNEL = "channel"
    mod.ReplyKeyboardMarkup = MagicMock()
    mod.KeyboardButton = MagicMock()
    mod.ReplyKeyboardRemove = MagicMock()
    mod.error.NetworkError = type("NetworkError", (OSError,), {})
    mod.error.TimedOut = type("TimedOut", (OSError,), {})
    mod.error.BadRequest = type("BadRequest", (Exception,), {})

    for name in ("telegram", "telegram.ext", "telegram.constants", "telegram.request"):
        sys.modules.setdefault(name, mod)
    sys.modules.setdefault("telegram.error", mod.error)


_ensure_telegram_mock()

from gateway.config import PlatformConfig
from gateway.platforms.telegram import TelegramAdapter


def _make_adapter(extra=None):
    config = PlatformConfig(enabled=True, token="test-token", extra=extra or {})
    adapter = TelegramAdapter(config)
    adapter._bot = AsyncMock()
    adapter._app = MagicMock()
    return adapter


class TestTelegramEnotPicker:
    @pytest.mark.asyncio
    async def test_sends_persistent_enot_reply_keyboard_for_hefest_profile(self):
        adapter = _make_adapter()
        mock_msg = MagicMock()
        mock_msg.message_id = 42
        adapter._bot.send_message = AsyncMock(return_value=mock_msg)

        with patch("gateway.platforms.telegram._active_profile_name", return_value="hefest"):
            result = await adapter.send("12345", "Готов к работе")

        assert result.success is True
        kwargs = adapter._bot.send_message.call_args[1]
        markup = kwargs["reply_markup"]
        assert markup is not None
        assert markup.keyboard[0][0].text == "ENOT"
        assert markup.resize_keyboard is True
        assert markup.is_persistent is True

    @pytest.mark.asyncio
    async def test_does_not_send_enot_reply_keyboard_for_other_profiles(self):
        adapter = _make_adapter()
        mock_msg = MagicMock()
        mock_msg.message_id = 42
        adapter._bot.send_message = AsyncMock(return_value=mock_msg)

        with patch("gateway.platforms.telegram._active_profile_name", return_value="default"):
            result = await adapter.send("12345", "Готов к работе")

        assert result.success is True
        kwargs = adapter._bot.send_message.call_args[1]
        assert "reply_markup" not in kwargs or kwargs["reply_markup"] is None

    @pytest.mark.asyncio
    async def test_enot_reply_keyboard_message_opens_picker_and_skips_agent(self):
        adapter = _make_adapter()
        adapter._enqueue_text_event = MagicMock()
        adapter.send_enot_picker = AsyncMock()
        message = MagicMock()
        message.text = "ENOT"
        update = MagicMock()
        update.message = message
        update.update_id = 100

        with patch("gateway.platforms.telegram._active_profile_name", return_value="hefest"), \
             patch.object(adapter, "_should_process_message", return_value=True), \
             patch.object(adapter, "_build_message_event") as build_event:
            event = MagicMock()
            event.source.chat_id = "12345"
            event.source.thread_id = None
            build_event.return_value = event

            await adapter._handle_text_message(update, MagicMock())

        adapter.send_enot_picker.assert_called_once_with("12345", metadata={})
        adapter._enqueue_text_event.assert_not_called()

    @pytest.mark.asyncio
    async def test_hide_keyboard_button_removes_reply_keyboard_and_skips_agent(self):
        adapter = _make_adapter()
        adapter._enqueue_text_event = MagicMock()
        message = MagicMock()
        message.text = "⌨️ Скрыть"
        update = MagicMock()
        update.message = message
        update.update_id = 101

        with patch("gateway.platforms.telegram._active_profile_name", return_value="hefest"), \
             patch.object(adapter, "_should_process_message", return_value=True), \
             patch.object(adapter, "_build_message_event") as build_event:
            event = MagicMock()
            event.source.chat_id = "12345"
            event.source.thread_id = None
            build_event.return_value = event

            await adapter._handle_text_message(update, MagicMock())

        adapter._bot.send_message.assert_called_once()
        kwargs = adapter._bot.send_message.call_args[1]
        assert kwargs["text"] == "Клавиатура ENOT скрыта. Чтобы вернуть её, напиши /enot_keyboard."
        assert kwargs["reply_markup"].remove_keyboard is True
        adapter._enqueue_text_event.assert_not_called()

    @pytest.mark.asyncio
    async def test_enot_keyboard_command_restores_reply_keyboard_and_skips_agent(self):
        adapter = _make_adapter()
        adapter.handle_message = AsyncMock()
        message = MagicMock()
        message.text = "/enot_keyboard"
        update = MagicMock()
        update.message = message
        update.update_id = 102

        with patch("gateway.platforms.telegram._active_profile_name", return_value="hefest"), \
             patch.object(adapter, "_should_process_message", return_value=True), \
             patch.object(adapter, "_build_message_event") as build_event:
            event = MagicMock()
            event.source.chat_id = "12345"
            event.source.thread_id = None
            build_event.return_value = event

            await adapter._handle_command(update, MagicMock())

        adapter._bot.send_message.assert_called_once()
        kwargs = adapter._bot.send_message.call_args[1]
        assert kwargs["text"] == "Клавиатура ENOT включена."
        assert kwargs["reply_markup"].keyboard[0][0].text == "ENOT"
        adapter.handle_message.assert_not_called()

    def test_builds_project_keyboard_from_collections(self):
        adapter = _make_adapter()
        collections = [
            {"id": "col-1", "name": "AI Studio Hub"},
            {"id": "col-2", "name": "Очень длинное название проекта " * 3},
        ]

        markup = adapter._build_enot_keyboard(collections, level="collection")

        labels = [row[0].text for row in markup.inline_keyboard]
        callbacks = [row[0].callback_data for row in markup.inline_keyboard]
        assert "AI Studio Hub" in labels
        assert "enot:c:0" in callbacks
        assert any(label.endswith("...") for label in labels)
        assert labels[-1] == "✗ Cancel"

    @pytest.mark.asyncio
    async def test_root_callback_lists_collections(self):
        adapter = _make_adapter()
        query = AsyncMock()
        query.data = "enot:root"
        query.message = MagicMock()
        query.message.chat_id = 12345
        query.from_user = MagicMock()
        query.from_user.id = "6254541422"
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()

        update = MagicMock()
        update.callback_query = query

        with patch.object(adapter, "_enot_api", return_value={"data": [{"id": "col-1", "name": "Проект"}]}):
            await adapter._handle_callback_query(update, MagicMock())

        query.edit_message_text.assert_called_once()
        kwargs = query.edit_message_text.call_args[1]
        assert "Select ENOT project" in kwargs["text"]
        labels = [row[0].text for row in kwargs["reply_markup"].inline_keyboard]
        assert "Проект" in labels

    @pytest.mark.asyncio
    async def test_document_callback_sends_document_link_to_chat(self):
        adapter = _make_adapter()
        adapter._enot_picker_state["12345"] = {
            "documents": [{"id": "doc-1", "urlId": "my-doc", "title": "Мой документ"}]
        }
        query = AsyncMock()
        query.data = "enot:d:0"
        query.message = MagicMock()
        query.message.chat_id = 12345
        query.from_user = MagicMock()
        query.from_user.id = "6254541422"
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()

        update = MagicMock()
        update.callback_query = query

        await adapter._handle_callback_query(update, MagicMock())

        adapter._bot.send_message.assert_called_once()
        kwargs = adapter._bot.send_message.call_args[1]
        assert kwargs["text"] == "https://anewera.yonote.ru/doc/my-doc"
        query.edit_message_text.assert_called_once()
