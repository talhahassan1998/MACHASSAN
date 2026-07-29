(function () {
  var pendingOrderRaw = sessionStorage.getItem('machassanVoiceOrder');
  if (pendingOrderRaw) {
    sessionStorage.removeItem('machassanVoiceOrder');
    var pendingForm = document.getElementById('checkout-form');
    if (pendingForm) {
      try {
        var pendingFields = JSON.parse(pendingOrderRaw);
        Object.keys(pendingFields).forEach(function (key) {
          if (key === 'payment_method') {
            var radio = pendingForm.querySelector('[name="payment"][value="' + pendingFields[key] + '"]');
            if (radio) radio.checked = true;
            return;
          }
          var input = pendingForm.querySelector('[name="' + key + '"]');
          if (input) input.value = pendingFields[key];
        });
        pendingForm.submit();
      } catch (err) {
        /* malformed payload, ignore */
      }
    }
  }

  var SpeechRecognitionCtor = window.SpeechRecognition || window.webkitSpeechRecognition;

  var fab = document.getElementById('voice-assistant-fab');
  var panel = document.getElementById('voice-assistant-panel');
  var closeBtn = document.getElementById('voice-assistant-close');
  var transcriptEl = document.getElementById('voice-assistant-transcript');
  var waveformEl = document.getElementById('voice-assistant-waveform');
  var micBtn = document.getElementById('voice-assistant-mic');
  var statusEl = document.getElementById('voice-assistant-status');

  if (!fab || !SpeechRecognitionCtor) {
    if (fab) fab.style.display = 'none';
    return;
  }

  var recognition = new SpeechRecognitionCtor();
  recognition.continuous = false;
  recognition.interimResults = true;
  recognition.lang = 'en-US';

  var interimBubble = null;

  function openPanel() {
    panel.classList.remove('hidden');
    fab.setAttribute('aria-expanded', 'true');
  }

  function closePanel() {
    panel.classList.add('hidden');
    fab.setAttribute('aria-expanded', 'false');
  }

  fab.addEventListener('click', function () {
    if (panel.classList.contains('hidden')) openPanel();
    else closePanel();
  });
  closeBtn.addEventListener('click', closePanel);

  function addBubble(text, who) {
    var p = document.createElement('p');
    p.className = who === 'user'
      ? 'text-gray-900 font-medium text-right'
      : 'text-gray-700';
    p.textContent = text;
    transcriptEl.appendChild(p);
    transcriptEl.scrollTop = transcriptEl.scrollHeight;
    return p;
  }

  function setListening(on) {
    micBtn.setAttribute('data-listening', on ? 'true' : 'false');
  }

  function setThinking(on) {
    waveformEl.classList.toggle('hidden', !on);
  }

  function showToast(message, isError) {
    var container = document.getElementById('voice-toast-container');
    if (!container) return;
    var toast = document.createElement('div');
    toast.className = 'voice-toast rounded-2xl px-4 py-3 text-sm font-medium shadow-lg border ' +
      (isError
        ? 'bg-red-50 border-red-200 text-machassan-red'
        : 'bg-green-50 border-green-200 text-green-700');
    toast.textContent = message;
    container.appendChild(toast);
    setTimeout(function () {
      toast.remove();
    }, 4000);
  }

  function fillCheckoutField(field, value) {
    var input = document.querySelector('#checkout-form [name="' + field + '"]');
    if (!input) return;
    input.value = value;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function patchCartBadges(count) {
    document.querySelectorAll('[data-cart-badge]').forEach(function (el) {
      el.textContent = count;
    });
    document.querySelectorAll('[data-cart-badge-wrapper]').forEach(function (el) {
      el.classList.toggle('hidden', !count);
    });
  }

  function speak(text) {
    if (!text || !window.speechSynthesis) return;
    window.speechSynthesis.cancel();
    var utter = new SpeechSynthesisUtterance(text);
    window.speechSynthesis.speak(utter);
  }

  function sendTurn(transcript) {
    setThinking(true);
    statusEl.textContent = 'Thinking...';

    fetch('/api/assistant/turn', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ transcript: transcript }),
    })
      .then(function (res) {
        if (!res.ok) {
          return res.json().catch(function () { return {}; }).then(function (data) {
            throw new Error(data.error || 'request_failed');
          });
        }
        return res.json();
      })
      .then(function (data) {
        if (data.reply_text) {
          addBubble(data.reply_text, 'assistant');
          speak(data.reply_text);
        }
        (data.ui_events || []).forEach(function (event) {
          if (event.type === 'toast') showToast(event.message, false);
          if (event.type === 'fill_field') fillCheckoutField(event.field, event.value);
        });
        if (typeof data.cart_count === 'number') {
          patchCartBadges(data.cart_count);
        }
        if (data.action && data.action.type === 'navigate' && data.action.url) {
          statusEl.textContent = 'Taking you there...';
          fetch('/api/assistant/reset', { method: 'POST' }).catch(function () {});
          setTimeout(function () {
            window.location.href = data.action.url;
          }, 600);
          return;
        }
        if (data.action && data.action.type === 'submit_order') {
          statusEl.textContent = 'Placing your order...';
          sessionStorage.setItem('machassanVoiceOrder', JSON.stringify(data.action.fields));
          fetch('/api/assistant/reset', { method: 'POST' }).catch(function () {});
          setTimeout(function () {
            window.location.href = '/checkout';
          }, 400);
          return;
        }
        statusEl.textContent = 'Tap the mic and start speaking';
      })
      .catch(function () {
        showToast('Voice assistant is temporarily unavailable — try again in a moment, or use the menu instead.', true);
        statusEl.textContent = 'Tap the mic and start speaking';
      })
      .finally(function () {
        setThinking(false);
      });
  }

  micBtn.addEventListener('click', function () {
    if (micBtn.getAttribute('data-listening') === 'true') {
      recognition.stop();
      return;
    }
    try {
      recognition.start();
    } catch (err) {
      /* already started */
    }
  });

  recognition.addEventListener('start', function () {
    setListening(true);
    statusEl.textContent = '🎤 Listening...';
    interimBubble = null;
  });

  recognition.addEventListener('result', function (e) {
    var transcript = '';
    for (var i = e.resultIndex; i < e.results.length; i++) {
      transcript += e.results[i][0].transcript;
    }
    if (!interimBubble) {
      interimBubble = addBubble(transcript, 'user');
    } else {
      interimBubble.textContent = transcript;
    }
  });

  recognition.addEventListener('error', function (e) {
    setListening(false);
    if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
      showToast('Microphone access denied — enable it in your browser settings to use voice ordering.', true);
    } else if (e.error === 'no-speech') {
      statusEl.textContent = "Didn't catch that — try again";
    } else {
      statusEl.textContent = 'Tap the mic and start speaking';
    }
  });

  recognition.addEventListener('end', function () {
    setListening(false);
    var finalText = interimBubble ? interimBubble.textContent.trim() : '';
    interimBubble = null;
    if (finalText) {
      sendTurn(finalText);
    } else {
      statusEl.textContent = 'Tap the mic and start speaking';
    }
  });
})();
