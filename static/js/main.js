document.addEventListener('DOMContentLoaded', function () {
  var toggle = document.getElementById('mobile-nav-toggle');
  var panel = document.getElementById('mobile-nav-panel');
  var iconOpen = document.getElementById('mobile-nav-icon-open');
  var iconClose = document.getElementById('mobile-nav-icon-close');

  if (toggle && panel) {
    toggle.addEventListener('click', function () {
      panel.classList.toggle('hidden');
      if (iconOpen && iconClose) {
        iconOpen.classList.toggle('hidden');
        iconClose.classList.toggle('hidden');
      }
    });
  }

  var profileToggle = document.getElementById('profile-menu-toggle');
  var profileDropdown = document.getElementById('profile-menu-dropdown');

  if (profileToggle && profileDropdown) {
    profileToggle.addEventListener('click', function (e) {
      e.stopPropagation();
      var isHidden = profileDropdown.classList.toggle('hidden');
      profileToggle.setAttribute('aria-expanded', String(!isHidden));
    });

    document.addEventListener('click', function (e) {
      if (!profileDropdown.classList.contains('hidden') && !profileDropdown.contains(e.target) && e.target !== profileToggle) {
        profileDropdown.classList.add('hidden');
        profileToggle.setAttribute('aria-expanded', 'false');
      }
    });

    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape') {
        profileDropdown.classList.add('hidden');
        profileToggle.setAttribute('aria-expanded', 'false');
      }
    });
  }
});
