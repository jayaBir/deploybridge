"""USD planning snapshot. See docs/phase6.md for official catalogs and exclusions."""

from decimal import Decimal as D

# RDS instance hour, gp3 GB-month, interface endpoint AZ-hour, log ingestion GB.
RATES = {
    "us-east-1": ("0.016", "0.115", "0.010", "0.50"),
    "eu-west-1": ("0.017", "0.127", "0.011", "0.57"),
}


def estimate(region: str, hours: int) -> tuple[D, D]:
    db, storage, endpoint, logs = map(D, RATES[region])
    task = D("0.25") * D("0.04048") + D("0.5") * D("0.004445")
    monthly = (
        (db + 8 * endpoint + 2 * task) * 730
        + 20 * storage
        + 4 * D("0.40")
        + D("0.10")
        + D("0.023")
    )
    # One GB endpoint traffic, 100 secret reads, 100 MB logs, 15 min migration.
    demo = (
        monthly * hours / 730
        + D("0.01")
        + 100 * D("0.000005")
        + D("0.1") * logs
        + task / 4
    )
    return monthly, demo


if __name__ == "__main__":
    for region in RATES:
        monthly, short = estimate(region, 2)
        print(
            f"{region} 730h base ${monthly:.2f} | 2h ${short:.2f} | 4h ${estimate(region, 4)[1]:.2f}"
        )
