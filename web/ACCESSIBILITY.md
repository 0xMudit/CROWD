# CROWD web accessibility

## Automated checks

`npm test` runs axe-core against rendered auction discovery, auction detail and bid form, buyer activity, seller listing form, and seller dashboard states. Tests assert zero axe violations for rules supported by jsdom. Color contrast is not evaluated in jsdom because it cannot render the page or provide a real canvas; check contrast in a browser before release. Axe-core reports findings for the rules it can evaluate automatically, while keyboard and screen-reader behavior still needs human review. [axe-core API](https://github.com/dequelabs/axe-core/blob/develop/doc/API.md)

## Responsive viewport expectations

The web layout switches at 850px, 700px, and 620px. Review browse cards and filters, the auction detail dialog and bid form, seller listing fields, and seller dashboard orders at these widths:

| Width | Expected behavior |
| --- | --- |
| 320px | No horizontal page overflow; controls stack; two browse cards remain readable |
| 375px | Mobile navigation and sticky tabs fit; detail and seller dialogs scroll vertically |
| 620px | Small-screen styles apply at the breakpoint without clipping dialogs |
| 700px | Detail and seller dashboard switch to the narrow layout |
| 850px | Browse cards and forms use the tablet layout |
| 1024px | Desktop navigation and multi-column browse layout fit |

Run the keyboard flow at desktop and mobile widths: Tab through navigation and filters, open an auction, Escape to close the dialog, enter a bid, navigate the seller form, trigger validation, and activate the field links in the error summary. Focus outlines use a high-contrast blue ring; reduced-motion preferences disable nonessential animation and smooth scrolling.

## Known review gaps

- Color contrast and focus visibility need browser-based review at each listed width.
- Screen-reader testing with VoiceOver, NVDA, or TalkBack has not been performed.
- Seller demo verification is only for development. It is not an accessible or production identity verification flow.
- Auction images are supplied by sellers; the UI currently uses the listing title as image alternative text rather than a seller-authored image description.
