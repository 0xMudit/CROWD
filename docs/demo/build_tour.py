"""Build the README's lightweight animated tour from committed product captures."""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ROOT = Path(__file__).resolve().parents[2]
IMAGE_DIR = ROOT / "docs" / "images"
OUTPUT = IMAGE_DIR / "crowd-demo.gif"
SIZE = (1280, 720)
BACKGROUND = (7, 10, 15)
PANEL = (18, 23, 32)
BLUE = (45, 125, 255)
WHITE = (247, 248, 250)
MUTED = (168, 177, 192)

FONT_DIR = Path("C:/Windows/Fonts")
FONT_BOLD = FONT_DIR / "segoeuib.ttf"
FONT_REGULAR = FONT_DIR / "segoeui.ttf"


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    if path.exists():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


SCENES = [
    (
        "Seller storefront",
        "Follow sellers, browse their listings,\nread reviews and start a conversation.",
        "seller.jpg",
        "landscape",
    ),
    (
        "Discover on mobile",
        "Search categories and explore live\npractice auctions from the Expo client.",
        "mobile-browse.jpg",
        "phone",
    ),
    (
        "Inspect an auction",
        "Review the current price, close time,\nand recent activity before bidding.",
        "mobile-auction.jpg",
        "phone",
    ),
    (
        "Buyer and seller journeys",
        "Find an item, list your own, message\na seller and follow the bid outcome.",
        "market-guide.jpg",
        "landscape",
    ),
]


def frame(title: str, description: str, image_name: str, layout: str) -> Image.Image:
    canvas = Image.new("RGB", SIZE, BACKGROUND)
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((34, 32, 1246, 688), radius=30, fill=PANEL, outline=(42, 53, 70), width=2)
    draw.rounded_rectangle((68, 65, 78, 111), radius=5, fill=BLUE)
    draw.text((99, 68), "CROWD  /  PRACTICE TOUR", font=font(FONT_BOLD, 22), fill=MUTED)
    draw.text((1208, 71), "RESUME DEMO", font=font(FONT_BOLD, 16), fill=BLUE, anchor="ra")
    draw.line((68, 126, 1212, 126), fill=(42, 53, 70), width=2)

    image = Image.open(IMAGE_DIR / image_name).convert("RGB")
    if layout == "phone":
        box = (600, 155, 930, 635)
        draw.rounded_rectangle(box, radius=24, fill=(3, 5, 8), outline=(64, 75, 95), width=3)
        fitted = ImageOps.contain(image, (box[2] - box[0] - 22, box[3] - box[1] - 22))
        x = box[0] + (box[2] - box[0] - fitted.width) // 2
        y = box[1] + (box[3] - box[1] - fitted.height) // 2
    else:
        box = (68, 157, 818, 634)
        draw.rounded_rectangle(box, radius=18, fill=(3, 5, 8), outline=(64, 75, 95), width=2)
        fitted = ImageOps.contain(image, (box[2] - box[0] - 16, box[3] - box[1] - 16))
        x = box[0] + (box[2] - box[0] - fitted.width) // 2
        y = box[1] + (box[3] - box[1] - fitted.height) // 2
    canvas.paste(fitted, (x, y))

    text_x = 872 if layout == "phone" else 862
    draw.text((text_x, 252), title, font=font(FONT_BOLD, 38), fill=WHITE)
    draw.rounded_rectangle((text_x, 315, text_x + 82, 323), radius=4, fill=BLUE)
    draw.multiline_text(
        (text_x, 356), description, font=font(FONT_REGULAR, 24), fill=MUTED, spacing=14
    )
    draw.multiline_text(
        (text_x, 501), "Practice auctions only\nNo real payments or goods", 
        font=font(FONT_BOLD, 18), fill=(120, 206, 180), spacing=8,
    )
    draw.text((68, 658), "Web + React Native  ·  India-first auction marketplace", font=font(FONT_REGULAR, 17), fill=MUTED)
    draw.text((1210, 658), "crowd-sand.vercel.app", font=font(FONT_REGULAR, 17), fill=MUTED, anchor="ra")
    return canvas.quantize(colors=144, method=Image.Quantize.MEDIANCUT)


def main() -> None:
    images = [frame(*scene) for scene in SCENES]
    images[0].save(
        OUTPUT,
        save_all=True,
        append_images=images[1:],
        duration=[3000, 2600, 2600, 3000],
        loop=0,
        optimize=True,
        disposal=2,
    )
    print(f"Wrote {OUTPUT.relative_to(ROOT)} ({OUTPUT.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
