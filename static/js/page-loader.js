(function () {
  var overlay = document.getElementById('page-loader');
  if (!overlay) return;

  function hideOverlay() {
    overlay.setAttribute('data-state', 'hidden');
  }

  function showOverlay() {
    overlay.setAttribute('data-state', 'visible');
  }

  window.addEventListener('pageshow', hideOverlay);
  if (document.readyState === 'complete') {
    hideOverlay();
  } else {
    window.addEventListener('load', hideOverlay);
  }

  document.addEventListener('click', function (e) {
    var link = e.target.closest('a[href]');
    if (!link) return;
    if (link.target === '_blank' || link.hasAttribute('download')) return;
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;

    var url;
    try {
      url = new URL(link.href, window.location.href);
    } catch (err) {
      return;
    }
    if (url.origin !== window.location.origin) return;
    var samePage = url.pathname === window.location.pathname && url.search === window.location.search;
    if (samePage && url.hash) return;

    showOverlay();
  });

  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form.tagName !== 'FORM' || e.defaultPrevented) return;

    if (form.method && form.method.toLowerCase() === 'get') {
      showOverlay();
      return;
    }

    var submitter = e.submitter || form.querySelector('button[type="submit"], input[type="submit"]');
    if (submitter && !submitter.disabled) {
      submitter.disabled = true;
      submitter.classList.add('opacity-80', 'cursor-wait');

      var text = submitter.textContent.trim();
      if (text) {
        submitter.setAttribute('data-original-html', submitter.innerHTML);
        submitter.innerHTML = '<span class="btn-spinner"></span> <span>' + text + '</span>';
      }
    }

    showOverlay();
  });

  window.addEventListener('pagehide', function () {
    document.querySelectorAll('[data-original-html]').forEach(function (btn) {
      btn.innerHTML = btn.getAttribute('data-original-html');
      btn.disabled = false;
      btn.classList.remove('opacity-80', 'cursor-wait');
    });
  });
})();
