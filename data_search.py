from pathlib import Path
import pandas as pd


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"


def export_inspectors(state_name):
    workbook_path = DATA_DIR / "inspectors.xlsx"

    if not workbook_path.is_file():
        raise FileNotFoundError(f"Inspector workbook not found: {workbook_path}")

    df = pd.read_excel(workbook_path)

    required_columns = {"State", "Inspector name", "Email ID"}
    missing = required_columns.difference(df.columns)
    if missing:
        raise ValueError(f"Workbook is missing columns: {sorted(missing)}")

    states = df["State"].fillna("").astype(str).str.strip().str.casefold()
    filtered = df.loc[
        states == state_name.strip().casefold(),
        ["Inspector name", "Email ID"]
    ]

    output_path = DATA_DIR / f"inspectors_{state_name}.csv"
    filtered.to_csv(output_path, index=False, encoding="utf-8-sig")

    print(f"Exported {len(filtered)} inspectors to {output_path}")
    return output_path


if __name__ == "__main__":
    export_inspectors("TX - Texas")
