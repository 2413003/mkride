# mkride.co.uk

The MK Ride website. GitHub Pages serves it from the `main` branch, so anything pushed to `main` goes live within a couple of minutes.

- `index.html` is the whole site. Each page is a `<section>`: mkride.co.uk/#book shows `book-section`.
- `assets/images` has the logo, the browser icons and `share.png`, the picture shown when someone shares the link.
- `404.html` is the "Page not found" page.

## Bookings

The form at mkride.co.uk/#book sends each booking to bookings@mkride.co.uk through FormSubmit (formsubmit.co), which is free and has no account.

- **Switching it on:** the first booking makes FormSubmit email an "Activate Form" link to that address. Until the link is tapped, the form tells people it didn't send and offers them an email with their answers filled in. A new address needs activating again.
- **The rules it checks:** 7am to 7pm, and 24 hours' notice. They are `OPENS`, `CLOSES` and `NOTICE` in the script, and also appear on the Opening Hours and Ride Policies pages, so change both.
- **Testing:** answer `https://formsubmit.co/**` inside the test browser, or every test lands in the inbox.
- **What it asks:** only what a ride can't be arranged without. The Privacy page says how the answers are used, so keep the two in step.
