#!/usr/bin/env python3
"""Estimation du coût mensuel de l'infrastructure AWS (eu-west-3) : avant / après optimisations.

Les prix unitaires ci-dessous sont des hypothèses : vérifiez-les dans l'AWS Pricing Calculator
avant de les citer. Seuls les prix EC2 t3.medium (on-demand 0,0472 $/h ; spot ~0,0083-0,0107 $/h)
ont été relevés (doit.com, novembre 2026) ; les autres sont des ordres de grandeur.
"""
HOURS = 730  # heures par mois

PRICES = {
    "eks_control_plane_h": 0.10,     # standard support
    "t3_medium_ondemand_h": 0.0472,  # relevé
    "t3_medium_spot_h": 0.0094,      # relevé (médiane des 3 zones)
    "nat_gateway_h": 0.048,          # à confirmer
    "nat_data_gb": 0.048,            # à confirmer
    "ebs_gp3_gb_month": 0.095,       # à confirmer
    "s3_standard_gb_month": 0.024,   # à confirmer
    "s3_ia_gb_month": 0.0135,        # à confirmer
    "kms_key_month": 1.0,
}

NODES = 2
EBS_NODES_GB = 30 * NODES
EBS_PVC_GB = 5 + 1  # postgres + rabbitmq
S3_GB = 20
NAT_GB = 30


def monthly(spot=False, nat_count=2, ia_share=0.0, hours_ratio=1.0, nodes=NODES):
    p = PRICES
    node_h = p["t3_medium_spot_h"] if spot else p["t3_medium_ondemand_h"]
    rows = {
        "Plan de contrôle EKS": p["eks_control_plane_h"] * HOURS * hours_ratio,
        f"{nodes} x t3.medium ({'spot' if spot else 'on-demand'})": node_h * HOURS * nodes * hours_ratio,
        f"NAT Gateway x{nat_count}": p["nat_gateway_h"] * HOURS * nat_count * hours_ratio + p["nat_data_gb"] * NAT_GB,
        "Volumes EBS gp3": p["ebs_gp3_gb_month"] * (EBS_NODES_GB + EBS_PVC_GB),
        "S3 (pièces jointes + sauvegardes)": S3_GB * ((1 - ia_share) * p["s3_standard_gb_month"] + ia_share * p["s3_ia_gb_month"]),
        "Clé KMS": p["kms_key_month"],
    }
    return rows


def show(title, rows):
    total = sum(rows.values())
    print(f"\n### {title}\n\n| Poste | $/mois |\n|---|---|")
    for k, v in rows.items():
        print(f"| {k} | {v:,.1f} |")
    print(f"| **Total** | **{total:,.1f}** |")
    return total


if __name__ == "__main__":
    base = show("Référence : 2 NAT (une par zone), nœuds on-demand, S3 Standard", monthly(nat_count=2))
    o1 = show("Optimisation 1 : une seule NAT Gateway (single_nat_gateway = true)", monthly(nat_count=1))
    o2 = show("+ Optimisation 2 : nœuds SPOT (node_capacity_type = SPOT)", monthly(nat_count=1, spot=True))
    o3 = show("+ Optimisation 3 : cycle de vie S3 (80 % des objets en Standard-IA)", monthly(nat_count=1, spot=True, ia_share=0.8))
    o4 = show("+ Optimisation 4 : cluster détruit hors démos (40 h/mois de fonctionnement)", monthly(nat_count=1, spot=True, ia_share=0.8, hours_ratio=40 / HOURS))
    print(f"\nÉconomie cumulée : {base:,.0f} -> {o3:,.0f} $/mois (-{(1 - o3 / base) * 100:.0f} %) avant extinction hors usage.")
