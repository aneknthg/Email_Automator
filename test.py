from urllib.parse import urlparse, unquote
import re


def extract_google_maps_address(url):

    if not url:
        return None

    parsed = urlparse(url)

    if "google.com" not in parsed.netloc:
        return None

    path = unquote(parsed.path)

    match = re.search(
        r"/maps/search/(.*)",
        path
    )

    if not match:
        return None

    address = match.group(1)

    # Remove query parameters if present.
    address = address.split("?")[0]

    # Clean encoded line breaks and separators.
    address = address.replace("\r", " ")
    address = address.replace("\n", " ")
    address = re.sub(r"\s+", " ", address)

    return address.strip(" +,")

def main():
    url="https://www.google.com/maps/search/"
    "312+Rising+Sun+Road+%0D%0A+%0D%0A+"
    "Bordentown,+NJ+08505,+USA?entry=gmail&source=g"
    print(extract_google_maps_address(url))

main()