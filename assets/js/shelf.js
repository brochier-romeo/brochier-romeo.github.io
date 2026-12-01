(() => {
  // Social & Diary: three books. Clicking a closed book (anywhere except its logo, which is a normal link)
  // opens it and pushes the other two to the sides. Clicking another book switches to it; clicking the wall,
  // pressing Esc or using the round button closes it again. Inside a book, the entries on the left page
  // choose which text shows on the right page, and the Letterboxd book has a "Sort by" dropdown.
  const shelf = document.querySelector(".shelf");
  if (!shelf) return;

  const books = Array.from(shelf.querySelectorAll(".book"));
  const closeButton = shelf.querySelector(".shelf-close");
  let current = null;

  /* ---------------------------------------------------------------- opening and closing the books */

  function render() {
    const others = books.filter((book) => book !== current);
    books.forEach((book) => {
      const isOpen = book === current;
      book.classList.toggle("is-open", isOpen);
      book.querySelector(".book-open").setAttribute("aria-expanded", String(isOpen));
      book.removeAttribute("data-slot");
    });
    shelf.toggleAttribute("data-open", Boolean(current));
    if (current) {
      others[0].setAttribute("data-slot", "left");
      others[1].setAttribute("data-slot", "right");
    }
  }

  function openBook(book) {
    closeMenus();
    current = book;
    render();
    if (closeButton) closeButton.focus({ preventScroll: true });
  }

  function closeBook() {
    closeMenus();
    const previous = current;
    current = null;
    render();
    if (previous) previous.querySelector(".book-open").focus({ preventScroll: true });
  }

  /* ---------------------------------------------------------------------------- choosing an entry */

  function selectEntry(button) {
    const book = button.closest(".book");
    book.querySelectorAll(".entry").forEach((entry) => {
      if (entry === button) entry.setAttribute("aria-current", "true");
      else entry.removeAttribute("aria-current");
    });
    book.querySelectorAll(".entry-text").forEach((text) => { text.hidden = text.id !== button.dataset.target; });
    const rightPage = book.querySelector(".page-right");
    if (rightPage) rightPage.scrollTop = 0;
  }

  /* ------------------------------------------------------------------------------ sort dropdown */

  // Letterboxd-style sorting (keys: reviewed, title, rating, year). Titles ignore a leading "The", "A", "Le"...
  const stripArticle = (title) => title.toLowerCase().replace(/^(the|a|an|le|la|les|l')\s*/, "");
  const sorters = {
    "reviewed-desc": (a, b) => b.reviewed - a.reviewed,
    "reviewed-asc": (a, b) => a.reviewed - b.reviewed,
    "title-asc": (a, b) => stripArticle(a.title).localeCompare(stripArticle(b.title)),
    "rating-desc": (a, b) => b.rating - a.rating,
    "rating-asc": (a, b) => a.rating - b.rating,
    "year-desc": (a, b) => b.year - a.year,
    "year-asc": (a, b) => a.year - b.year,
  };

  function sortEntries(sort, value) {
    const page = sort.closest(".page-left");
    const list = page.querySelector(".entries");
    const compare = sorters[value];
    if (!list || !compare) return;
    const rows = Array.from(list.children).map((item) => ({
      item,
      title: item.dataset.title || "",
      reviewed: Number(item.dataset.reviewed) || 0,
      rating: Number(item.dataset.rating) || 0,
      year: Number(item.dataset.year) || 0,
    }));
    rows.sort((a, b) => compare(a, b) || b.reviewed - a.reviewed);   // ties: newest review first
    rows.forEach((row) => list.appendChild(row.item));
    page.scrollTop = 0;
  }

  const parts = (sort) => ({
    button: sort.querySelector(".sort-button"),
    menu: sort.querySelector(".sort-menu"),
    options: Array.from(sort.querySelectorAll('[role="option"]')),
  });

  function setActive(sort, index) {
    const { menu, options } = parts(sort);
    const next = Math.max(0, Math.min(options.length - 1, index));
    options.forEach((option, i) => option.classList.toggle("is-active", i === next));
    menu.setAttribute("aria-activedescendant", options[next].id);
    if (options[next].scrollIntoView) options[next].scrollIntoView({ block: "nearest" });
  }

  function closeMenus(returnFocus) {
    shelf.querySelectorAll(".sort-menu:not([hidden])").forEach((menu) => {
      const sort = menu.closest(".sort");
      const { button } = parts(sort);
      menu.hidden = true;
      button.setAttribute("aria-expanded", "false");
      if (returnFocus) button.focus({ preventScroll: true });
    });
  }

  function openMenu(sort) {
    closeMenus();
    const { button, menu, options } = parts(sort);
    menu.hidden = false;
    button.setAttribute("aria-expanded", "true");
    setActive(sort, Math.max(0, options.findIndex((option) => option.getAttribute("aria-selected") === "true")));
    menu.focus({ preventScroll: true });
  }

  function chooseOption(sort, option) {
    const { button, options } = parts(sort);
    options.forEach((o) => o.setAttribute("aria-selected", String(o === option)));
    button.querySelector(".sort-value").textContent = option.textContent;
    sortEntries(sort, option.dataset.value);
    closeMenus(true);
  }

  /* ------------------------------------------------------------------------------------ events */

  shelf.addEventListener("click", (event) => {
    const target = event.target;
    if (target.closest("a")) return;                                  // logo, back link and "read on..." links
    const sortButton = target.closest(".sort-button");
    if (sortButton) {
      const sort = sortButton.closest(".sort");
      if (sortButton.getAttribute("aria-expanded") === "true") closeMenus(); else openMenu(sort);
      return;
    }
    const option = target.closest('.sort-menu [role="option"]');
    if (option) { chooseOption(option.closest(".sort"), option); return; }
    if (!target.closest(".sort")) closeMenus();                       // a click anywhere else shuts the menu
    if (target.closest(".shelf-close")) { closeBook(); return; }
    const entry = target.closest(".entry");
    if (entry) { selectEntry(entry); return; }
    const opener = target.closest(".book-open");
    if (opener) { openBook(opener.closest(".book")); return; }
    if (target.closest(".book")) return;                              // clicks on the open pages do nothing
    if (current) closeBook();                                         // click on the wall
  });

  shelf.addEventListener("keydown", (event) => {
    const target = event.target;
    const menu = target.closest && target.closest(".sort-menu");
    if (menu) {
      const sort = menu.closest(".sort");
      const { options } = parts(sort);
      const active = Math.max(0, options.findIndex((option) => option.classList.contains("is-active")));
      const keys = {
        ArrowDown: () => setActive(sort, active + 1),
        ArrowUp: () => setActive(sort, active - 1),
        Home: () => setActive(sort, 0),
        End: () => setActive(sort, options.length - 1),
        Enter: () => chooseOption(sort, options[active]),
        " ": () => chooseOption(sort, options[active]),
        Escape: () => closeMenus(true),
      };
      if (keys[event.key]) { event.preventDefault(); keys[event.key](); }
      else if (event.key === "Tab") closeMenus();
      return;
    }
    const button = target.closest && target.closest(".sort-button");
    if (button && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      openMenu(button.closest(".sort"));
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && current && !event.defaultPrevented) closeBook();
  });

  render();
})();
