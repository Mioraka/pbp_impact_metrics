"""Import the public research snapshots at a fixed revision."""
from hashlib import sha256
from pathlib import Path
import requests

REV = "0b22082c6714b1bae929f28316686cc393a8981f"
URL = f"https://raw.githubusercontent.com/Mioraka/NBA_Expected_FT_Model/{REV}/data/"
HASHES = {
    "raw/NBA_FT_Dist_League.xlsx": "0b1bf6619ae112af684506be2f40a562babb507db7133e8664320cfabdaf0c1d",
    "raw/NBA_FT_Dist_Player.xlsx": "c6015ee9fc4ffa224a4edbff238877f368c22e730f6c668a4280e4165b40d580",
    "processed/player_shooting_foul_details.parquet": "504b9dad7b3087498963f846807f31b0f2b095884980acf1bedd58b07645b8f1",
}


def ensure(folder):
    for name, digest in HASHES.items():
        path = Path(folder) / name
        if path.exists():
            data = path.read_bytes()
        else:
            response = requests.get(URL + name, timeout=120)
            response.raise_for_status()
            data = response.content
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Unexpected file content: {name}")
        if not path.exists():
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
