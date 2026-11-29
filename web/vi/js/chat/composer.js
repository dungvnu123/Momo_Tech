$('#chat-text').oninput = event => {
  $('#chat-count').textContent = `${formatCount(event.target.value.length)} / 4.000`;
};
document.querySelectorAll('[data-chat-prompt]').forEach(button => {
  button.onclick = () => {
    $('#chat-text').value = button.dataset.chatPrompt;
    $('#chat-text').dispatchEvent(new Event('input'));
    $('#chat-text').focus();
  };
});
function clearChatImage() {
  CHAT.image = null;
  $('#chat-image').value = '';
  $('#chat-image-preview').hidden = true;
  $('#chat-image-preview img').removeAttribute('src');
}
$('#chat-remove-image').onclick = clearChatImage;
$('#chat-image').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  const epoch = CHAT.epoch;
  try {
    if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 2 * 1024 * 1024) throw new Error('Chọn ảnh PNG, JPEG hoặc WebP tối đa 2 MB.');
    const data = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Không đọc được ảnh.'));
      reader.readAsDataURL(file);
    });
    if (epoch !== CHAT.epoch) return;
    CHAT.image = data;
    $('#chat-image-preview img').src = data;
    $('#chat-image-name').textContent = file.name;
    $('#chat-image-preview').hidden = false;
    $('#chat-error').hidden = true;
  } catch (error) {
    if (epoch === CHAT.epoch) chatError(error);
  }
};

function chatRequestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = [...bytes].map(value => value.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;
}

$('#chat-form').onsubmit = async event => {
  event.preventDefault();
  if (CHAT.busy) return;
  const message = $('#chat-text').value.trim(),
    image = CHAT.image;
  if (!message && !image) {
    chatError(new Error('Hãy nhập tin nhắn hoặc chọn một ảnh.'));
    return;
  }
  const epoch = CHAT.epoch;
  const signature = JSON.stringify({
    message,
    image
  });
  if (CHAT.pending?.signature !== signature) CHAT.pending = {
    signature,
    requestId: chatRequestId()
  };
  const requestId = CHAT.pending.requestId;
  chatBusy(true);
  $('#chat-error').hidden = true;
  try {
    if (!CHAT.id) {
      const created = await chatApi('conversations', {});
      if (epoch !== CHAT.epoch) return;
      CHAT.id = created.conversation_id;
    }
    if (!CHAT.turns.some(turn => turn.request_id === requestId)) CHAT.turns.push({
      request_id: requestId,
      message: message || '[Ảnh tin nhắn]',
      status: 'running'
    });
    renderChat();
    const answer = await chatApi(`conversations/${CHAT.id}/messages`, {
      request_id: requestId,
      message,
      image
    });
    if (epoch !== CHAT.epoch) return;
    const turn = CHAT.turns.find(item => item.request_id === requestId);
    Object.assign(turn, {
      status: 'completed',
      image_text: answer.image_text,
      response: answer
    });
    CHAT.pending = null;
    $('#chat-text').value = '';
    $('#chat-count').textContent = '0 / 4.000';
    clearChatImage();
    renderChat();
    await chatConversations();
  } catch (error) {
    if (epoch === CHAT.epoch) {
      const turn = CHAT.turns.find(item => item.request_id === requestId);
      if (turn && !turn.response) turn.status = 'failed';
      renderChat();
      chatError(error);
    }
  } finally {
    if (epoch === CHAT.epoch) chatBusy(false);
  }
};
