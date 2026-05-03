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
    async def test_sends_collapsible_enot_reply_keyboard_for_all_profiles_by_default(self):
        adapter = _make_adapter()
        mock_msg = MagicMock()
        mock_msg.message_id = 42
        adapter._bot.send_message = AsyncMock(return_value=mock_msg)

        with patch("gateway.platforms.telegram._active_profile_name", return_value="default"):
            result = await adapter.send("12345", "Готов к работе")

        assert result.success is True
        kwargs = adapter._bot.send_message.call_args[1]
        markup = kwargs["reply_markup"]
        assert markup is not None
        assert len(markup.keyboard) == 1
        labels = [button.text for button in markup.keyboard[0]]
        assert labels == ["📎 ENOT", "⏏️ ENOT"]
        assert markup.resize_keyboard is True
        assert getattr(markup, "is_persistent", False) is False

    @pytest.mark.asyncio
    async def test_can_disable_enot_reply_keyboard_with_config_extra(self):
        adapter = _make_adapter(extra={"enot_picker_enabled": False})
        mock_msg = MagicMock()
        mock_msg.message_id = 42
        adapter._bot.send_message = AsyncMock(return_value=mock_msg)

        with patch("gateway.platforms.telegram._active_profile_name", return_value="hefest"):
            result = await adapter.send("12345", "Готов к работе")

        assert result.success is True
        kwargs = adapter._bot.send_message.call_args[1]
        assert "reply_markup" not in kwargs or kwargs["reply_markup"] is None

    @pytest.mark.asyncio
    async def test_attach_enot_reply_keyboard_message_opens_picker_and_skips_agent(self):
        adapter = _make_adapter()
        adapter._enqueue_text_event = MagicMock()
        adapter.send_enot_picker = AsyncMock()
        message = MagicMock()
        message.text = "📎 ENOT"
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
    async def test_export_enot_reply_keyboard_message_sends_last_message_to_enot_and_skips_agent(self):
        adapter = _make_adapter()
        adapter._enqueue_text_event = MagicMock()
        adapter.send_last_message_to_enot = AsyncMock()
        message = MagicMock()
        message.text = "⏏️ ENOT"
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

        adapter.send_last_message_to_enot.assert_called_once_with("12345", metadata={})
        adapter._enqueue_text_event.assert_not_called()


    @pytest.mark.asyncio
    async def test_export_button_opens_mode_menu_instead_of_creating_immediately(self):
        adapter = _make_adapter()
        adapter._last_sent_text_by_chat["12345"] = "Текст для ENOT"
        mock_msg = MagicMock()
        mock_msg.message_id = 77
        adapter._bot.send_message = AsyncMock(return_value=mock_msg)

        result = await adapter.send_last_message_to_enot("12345", metadata={})

        assert result.success is True
        adapter._bot.send_message.assert_called_once()
        kwargs = adapter._bot.send_message.call_args[1]
        assert "Куда отправить в ENOT" in kwargs["text"]
        labels = [row[0].text for row in kwargs["reply_markup"].inline_keyboard]
        callbacks = [row[0].callback_data for row in kwargs["reply_markup"].inline_keyboard]
        assert labels[:2] == ["➕ Новый документ", "⬇️ Добавить в документ"]
        assert callbacks[:2] == ["enot:send:new", "enot:send:append"]

    @pytest.mark.asyncio
    async def test_export_new_collection_callback_lists_collections(self):
        adapter = _make_adapter()
        adapter._enot_picker_state["12345"] = {"export_text": "Текст для ENOT"}
        query = AsyncMock()
        query.data = "enot:send:new"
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

        kwargs = query.edit_message_text.call_args[1]
        assert "Выбери проект для нового документа" in kwargs["text"]
        callbacks = [row[0].callback_data for row in kwargs["reply_markup"].inline_keyboard]
        assert "enot:nc:0" in callbacks

    @pytest.mark.asyncio
    async def test_export_new_collection_choice_creates_document_in_selected_collection(self):
        adapter = _make_adapter()
        adapter._enot_picker_state["12345"] = {
            "export_text": "# Заголовок\n\nТекст для ENOT",
            "collections": [{"id": "col-1", "name": "Проект"}],
        }
        query = AsyncMock()
        query.data = "enot:nc:0"
        query.message = MagicMock()
        query.message.chat_id = 12345
        query.from_user = MagicMock()
        query.from_user.id = "6254541422"
        query.answer = AsyncMock()
        query.edit_message_text = AsyncMock()
        update = MagicMock()
        update.callback_query = query

        with patch.object(adapter, "_enot_api", return_value={"data": {"id": "doc-1", "urlId": "new-doc", "title": "Заголовок"}}) as api:
            await adapter._handle_callback_query(update, MagicMock())

        api.assert_called_once()
        method, payload = api.call_args.args
        assert method == "documents.create"
        assert payload["collectionId"] == "col-1"
        assert payload["text"] == "# Заголовок\n\nТекст для ENOT"
        adapter._bot.send_message.assert_called_once()
        assert "https://anewera.yonote.ru/doc/new-doc" in adapter._bot.send_message.call_args[1]["text"]

    @pytest.mark.asyncio
    async def test_export_append_document_choice_appends_text_to_selected_document(self):
        adapter = _make_adapter()
        adapter._enot_picker_state["12345"] = {
            "export_text": "Текст для ENOT",
            "documents": [{"id": "doc-1", "urlId": "target-doc", "title": "Документ"}],
            "export_mode": "append",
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

        with patch.object(adapter, "_enot_api", return_value={"data": {"id": "doc-1", "urlId": "target-doc", "title": "Документ"}}) as api:
            await adapter._handle_callback_query(update, MagicMock())

        method, payload = api.call_args.args
        assert method == "documents.update"
        assert payload["id"] == "doc-1"
        assert payload["append"] is True
        assert "Текст для ENOT" in payload["text"]
        adapter._bot.send_message.assert_called_once()
        assert "Добавил в ENOT" in adapter._bot.send_message.call_args[1]["text"]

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
