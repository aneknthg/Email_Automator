import pandas as pd

source = "/Users/aneka/Downloads/Email Sending Agent 4/data/inspectors.xlsx"
output = "/Users/aneka/Downloads/Email Sending Agent 4/data/inspectors_merged.csv"

sheets = pd.read_excel(source, sheet_name=None)
merged = pd.concat(
    [df.assign(**{"Original Sheet": sheet}) for sheet, df in sheets.items()],
    ignore_index=True,
)
merged.to_csv(output, index=False)