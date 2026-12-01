(() => {
  // Social & Diary: three books. Clicking a closed book (anywhere except its logo, which is a normal link)
  // opens it and pushes the other two to the sides. Clicking another book switches to it; clicking the wall,
  // pressing Esc or using the round button closes it again. Inside a book, the entries on the left page
  // choose which text shows on the right page.
  const shelf = document.querySelector(".shelf");
  if (!shelf) return;

  const books = Array.from(shelf.querySelectorAll(".book"));
  const closeButton = shelf.querySelector(".shelf-close");
  let current = null;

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
    current = book;
    render();
    if (closeButton) closeButton.focus({ preventScroll: true });
  }

  function closeBook() {
    const previous = current;
    current = null;
    render();
    if (previous) previous.querySelector(".book-open").focus({ preventScroll: true });
  }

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

  shelf.addEventListener("click", (event) => {
    if (event.target.closest("a")) return;                       // logo and back link behave as links
    if (event.target.closest(".shelf-close")) { closeBook(); return; }
    const entry = event.target.closest(".entry");
    if (entry) { selectEntry(entry); return; }
    const opener = event.target.closest(".book-open");
    if (opener) { openBook(opener.closest(".book")); return; }
    if (event.target.closest(".book")) return;                   // clicks on the open pages do nothing
    if (current) closeBook();                                    // click on the wall
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && current) closeBook();
  });

  render();
})();
