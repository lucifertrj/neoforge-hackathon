"""Download the page's stock photos from Unsplash's image server. All were picked from
searches filtered to the free Unsplash licence. Skips photos already on disk."""
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "web" / "public" / "photos"
PHOTOS = {  # file name: (image on images.unsplash.com, photo page id)
    "hero": ("1617103996702-96ff29b1c467", "85pCvDWDMmI"),
    "room-white": ("1633505899118-4ca6bd143043", "x3mSC1WnWhc"),
    "sofa-blue": ("1484101403633-562f891dc89a", "2dcYhvbHV-M"),
    "sofa-green": ("1631510083755-11ecb5172d81", "ml2RSaDME-k"),
    "sofa-brown": ("1554995207-c18c203602cb", "L7EwHkq1B2s"),
    "sofa-black": ("1550581190-9c1c48d21d6c", "GZ5cKOgeIB0"),
    "sofa-grey": ("1646592492173-bef7e6970735", "hD9niSs7rzU"),
    "sofa-white": ("1759722665610-e13e59aa117b", "YEH_y2VZiis"),
    "chair-blue": ("1578894622188-098059daa59e", "cSeCb6D_V4w"),
    "chair-grey": ("1653971858270-c6f28319797c", "vWyq7C2lfFg"),
    "chair-red": ("1750024774702-1fd1a377fdfb", "jAYDj_NlLVw"),
    "chair-brown": ("1653928070134-d7095e608c61", "ypixZz6KNFE"),
    "chair-black": ("1653242370311-8f28f952cc04", "bYirLhk5_EA"),
    "chair-yellow": ("1783076266737-d392ac3960c5", "TXjwG7Oauag"),
    "stool-brown": ("1772016127953-19bb88908950", "Sfz7eEMpR7s"),
    "stool-white": ("1682888813726-24adc990e6f7", "ahQMzqHrw5I"),
    "stool-black": ("1771862956369-c840b0a1fc9d", "Kskxj4M8jmI"),
    "bed-white": ("1631048501786-4e97f20eac71", "AJCs3SvOzRg"),
    "bed-brown": ("1634207522611-74c4024941a0", "o_O6lKAggww"),
    "bed-grey": ("1684182311355-dd9e6ea41cb6", "q6Oo6UEc7VE"),
    "bed-black": ("1586105251261-72a756497a11", "kyt0PkBSCNQ"),
    "dining-brown": ("1756470843828-617611d35cf6", "u38d5-suSAU"),
    "dining-black": ("1726502157980-1ee032cf5511", "SJM99IAjWWE"),
    "coffee-brown": ("1777513538143-8525eb3943f6", "6OCmgz7n4fM"),
    "coffee-white": ("1563637329737-328724d1394d", "d74sP6dnt_I"),
    "desk-brown": ("1697807665472-908cfe732b8e", "wDFwfdH6aEA"),
    "desk-white": ("1623177579213-7efd042e73c0", "hPCFOFtmNls"),
    "office": ("1622128082634-1f9742839291", "9qaKxU20GjY"),
    "tv-white": ("1780042731953-15dd1b3b5f00", "HWAyAtxbDVk"),
    "tv-brown": ("1631679893114-7957e44879db", "xyygOyZO5VA"),
    "nightstand-brown": ("1630835016348-ba2854bbf78b", "DeYym9Ji6LI"),
    "nightstand-white": ("1704428381540-b5be472a4d17", "ym5zyvzSwqI"),
    "nightstand-green": ("1797679331151-351ee5d2dc60", "Ngiehs7-o3A"),
    "drawers-brown": ("1629227814452-20e84848ba00", "IMXuRVfHTdo"),
    "drawers-white": ("1565374208558-9e8413afd35d", "TX7W6kx_Rww"),
    "drawers-black": ("1772567732956-08e173d62f49", "5Bzm712esMQ"),
    "shelf-brown": ("1594620302200-9a762244a156", "JzrpTIuooFc"),
    "shelf-white": ("1683181181200-497e87dc6d4c", "drvV17ILSjs"),
    "rug-blue": ("1766663769869-359d473a0f37", "8XSl_YNdd3w"),
    "rug-red": ("1580229064033-d6cf020b2cf2", "OHuzoS5hTbk"),
    "rug-round": ("1572427734596-97f893e2536c", "rSGdLWXpKzk"),
    "rug-pattern": ("1752568583323-92145f90e6a8", "RXzSD7rYByk"),
    "lamp-table": ("1517991104123-1d56a6e81ed9", "pdIwPL3HU2s"),
    "lamp-floor": ("1494438639946-1ebd1d20bf85", "3LTht2nxd34"),
    "light-ceiling": ("1513506003901-1e6a229e2d15", "pxoZSTdAzeU"),
    "light-wood": ("1536626071326-72cd66f4b28f", "5OhXKayVEOU"),
    "mirror-round": ("1617228206053-477863025d9c", "ioQfNwEasdw"),
    "mirror-gold": ("1691751678147-fe3b11024990", "ZA0weHVvFaY"),
    "art": ("1764010533326-c6916f3d6252", "NaqJJyzex08"),
    "cushion": ("1531877025030-f7696a50770f", "SQuY313aZyA"),
    "cushion-yellow": ("1592789705501-f9ae4278a9c9", "_peqvnRW7tc"),
    "curtains": ("1668116376340-a792be95084c", "5yVTu-ubg7w"),
    "patio": ("1613685302957-3a6fc45346ef", "Tk1pmgowG0w"),
    "patio-dining": ("1617887021567-fe8d2480bd96", "Ja9KHBwMWWg"),
    "faucet": ("1613849925496-e6d683c091f1", "Tcfe-NeiRNI"),
    "sink": ("1595428774862-a79ab68dbabb", "xFXQDfE0N10"),
    "kitchen": ("1556909172-6ab63f18fd12", "A_L2xNKgENg"),
    "tile": ("1580398828792-09bcf359539f", "DvuCshA8PEs"),
}


def save(item):
    name, (image, _) = item
    path = OUT / f"{name}.jpg"
    if not path.exists():
        size = "w=2200&q=70" if name == "hero" else "w=900&q=66"
        path.write_bytes(urllib.request.urlopen(f"https://images.unsplash.com/photo-{image}?fm=jpg&fit=max&{size}", timeout=30).read())


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(save, PHOTOS.items()))
    (OUT.parents[1] / "src" / "credits.json").write_text(json.dumps({n: f"https://unsplash.com/photos/{pid}" for n, (_, pid) in PHOTOS.items()}, indent=1))
    print(len(PHOTOS), "photos,", round(sum(f.stat().st_size for f in OUT.glob("*.jpg")) / 1e6, 1), "MB")
