const CHAT = {
  id: null,
  turns: [],
  epoch: 0,
  loaded: false,
  busy: false,
  image: null,
  pending: null,
  poll: null
};

async function chatApi(path, body) {
  const response = await fetch('../api/khach/chat/' + path, {
    ...(body !== undefined ? {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(body)
    } : {}),
    signal: AbortSignal.timeout(body && path.endsWith('/messages') ? 135000 : 25000)
  });
  if (response.status === 401) {
    go('login');
    throw new Error('Phiên đã hết, hãy đăng nhập lại.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Chưa thực hiện được yêu cầu. Hãy thử lại.');
  return data;
}

function chatBusy(value) {
  CHAT.busy = value;
  ['#chat-send', '#chat-text', '#chat-image', '#chat-new', '#chat-conversation', '#chat-reload', '#chat-remove-image'].forEach(selector => {
    $(selector).disabled = value;
  });
  $('#chat-status').textContent = value ? 'Đang đọc và đối chiếu thông tin…' : '';
  $('#chat-form').setAttribute('aria-busy', String(value));
}

function resetChat() {
  CHAT.epoch++;
  clearTimeout(CHAT.poll);
  Object.assign(CHAT, {
    id: null,
    turns: [],
    loaded: false,
    image: null,
    pending: null
  });
  chatBusy(false);
  $('#chat-text').value = '';
  $('#chat-count').textContent = '0 / 4.000';
  $('#chat-image').value = '';
  $('#chat-image-preview').hidden = true;
  $('#chat-image-preview img').removeAttribute('src');
  $('#chat-conversation').innerHTML = '<option value="">Cuộc trò chuyện mới</option>';
  $('#chat-error').hidden = true;
  renderChat();
}

function chatError(error) {
  $('#chat-error').textContent = error.name === 'TimeoutError' ? 'Phản hồi quá lâu. Mở lại hội thoại để xem kết quả hoặc gửi lại cùng nội dung.' :
    error instanceof TypeError ? 'Mất kết nối tới chatbot. Bạn có thể tải lại kết quả hoặc gửi lại.' : error.message;
  $('#chat-error').hidden = false;
}
