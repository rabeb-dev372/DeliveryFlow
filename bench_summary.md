# Benchmark DeliveryFlow

30 jeux aléatoires par taille, limite solveur 2 s. Données simulées : les gains démontrent la méthode, pas une performance réelle.

| n | référence | gain coût/commande (%) moy. | écart-type | gain km/commande (%) moy. | optimisé ≤ référence (% jeux) | commandes servies (réf.) | commandes servies (opt.) | à l'heure réf. (%) | à l'heure opt. (%) | calcul opt. moy. (s) |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | naïf | 52.1 | 6.4 | 42.1 | 100 | 10.0 | 10.0 | 93.3 | 100.0 | 2.0 |
| 10 | plus proche voisin | 39.8 | 13.9 | 29.4 | 100 | 10.0 | 10.0 | 100.0 | 100.0 | 2.0 |
| 20 | naïf | 43.4 | 4.8 | 54.1 | 100 | 20.0 | 20.0 | 85.5 | 100.0 | 2.0 |
| 20 | plus proche voisin | 32.7 | 4.9 | 34.0 | 100 | 19.6 | 20.0 | 100.0 | 100.0 | 2.0 |
| 40 | naïf | 52.8 | 6.1 | 69.2 | 100 | 39.9 | 40.0 | 80.9 | 100.0 | 2.0 |
| 40 | plus proche voisin | 34.0 | 9.2 | 45.2 | 100 | 39.9 | 40.0 | 100.0 | 100.0 | 2.0 |
