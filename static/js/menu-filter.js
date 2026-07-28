document.addEventListener('DOMContentLoaded', function () {
  var tabs = document.querySelectorAll('[data-category-tab]');
  var cards = document.querySelectorAll('[data-product-card]');

  tabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      var selected = tab.getAttribute('data-category-tab');

      tabs.forEach(function (t) {
        t.classList.remove('bg-machassan-red', 'text-white');
        t.classList.add('bg-white', 'text-gray-700', 'border');
      });
      tab.classList.remove('bg-white', 'text-gray-700', 'border');
      tab.classList.add('bg-machassan-red', 'text-white');

      cards.forEach(function (card) {
        var category = card.getAttribute('data-category');
        var show = selected === 'all' || category === selected;
        card.classList.toggle('hidden', !show);
      });
    });
  });
});
