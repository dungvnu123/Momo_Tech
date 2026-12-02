async function chatConversations() {
  const epoch = CHAT.epoch;
  const data = await chatApi('conversations');
  if (epoch !== CHAT.epoch) return;
  $('#chat-conversation').innerHTML = '<option value="">Cuộc trò chuyện mới</option>' + data.items.map(item => `<option value="${esc(item.conversation_id)}">${esc(item.title)}</option>`).join('');
  $('#chat-conversation').value = CHAT.id || '';
  return data.items;
}

async function readChat(id, epoch) {
  const data = await chatApi('conversations/' + id);
  if (epoch !== CHAT.epoch || CHAT.id !== id) return;
  CHAT.turns = data.turns;
  renderChat();
  const running = data.turns.some(turn => turn.status === 'running');
  chatBusy(running);
  if (running) CHAT.poll = setTimeout(() => readChat(id, epoch).catch(error => {
    if (epoch === CHAT.epoch) {
      chatBusy(false);
      chatError(error);
    }
  }), 2000);
}

async function selectChat(id) {
  clearTimeout(CHAT.poll);
  const epoch = ++CHAT.epoch;
  Object.assign(CHAT, {
    id: id || null,
    turns: [],
    pending: null,
    image: null
  });
  $('#chat-image').value = '';
  $('#chat-image-preview').hidden = true;
  $('#chat-image-preview img').removeAttribute('src');
  $('#chat-text').value = '';
  $('#chat-count').textContent = '0 / 4.000';
  $('#chat-error').hidden = true;
  renderChat();
  chatBusy(!!id);
  try {
    if (id) await readChat(id, epoch);
  } catch (error) {
    if (epoch === CHAT.epoch) {
      chatBusy(false);
      chatError(error);
    }
  }
}

async function chatScreen() {
  if (CHAT.loaded) return;
  CHAT.loaded = true;
  const epoch = CHAT.epoch;
  try {
    const items = await chatConversations();
    if (epoch === CHAT.epoch && !CHAT.id && !CHAT.turns.length && !CHAT.busy && !$('#chat-text').value.trim() && !CHAT.image && items?.length) {
      $('#chat-conversation').value = items[0].conversation_id;
      await selectChat(items[0].conversation_id);
    }
  } catch (error) {
    if (epoch === CHAT.epoch) {
      CHAT.loaded = false;
      chatError(error);
    }
  }
}

$('#chat-new').onclick = () => {
  $('#chat-conversation').value = '';
  selectChat('');
};
$('#chat-conversation').onchange = event => selectChat(event.target.value);
$('#chat-reload').onclick = async () => {
  $('#chat-error').hidden = true;
  try {
    if (CHAT.id) await readChat(CHAT.id, CHAT.epoch);
    else {
      CHAT.loaded = false;
      await chatScreen();
    }
  } catch (error) {
    chatError(error);
  }
};
function openInboxChatDraft(text) {
  if (CHAT.busy) {
    go('chat');
    return;
  }
  selectChat('');
  CHAT.loaded = true;
  go('chat');
  $('#chat-text').value = text.slice(0, $('#chat-text').maxLength);
  $('#chat-text').dispatchEvent(new Event('input'));
  $('#chat-text').focus();
  chatConversations().catch(chatError);
}
$('#m-chat').onclick = () => openInboxChatDraft('Tin nhắn này có đáng ngờ không?\n\n' + (CUR?.body || ''));
