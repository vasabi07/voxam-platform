# Physics

**Example 3.4** The resistance of the platinum wire of a platinum resistance thermometer at the ice point is $5 \, \Omega$ and at steam point is $5.23 \, \Omega$. When the thermometer is inserted in a hot bath, the resistance of the platinum wire is $5.795 \, \Omega$. Calculate the temperature of the bath.

**Solution** $R_0 = 5 \, \Omega$, $R_{100} = 5.23 \, \Omega$ and $R_t = 5.795 \, \Omega$

Now,
$$
t = \frac{R_t - R_0}{R_{100} - R_0} \times 100, \quad R_t = R_0 (1 + \alpha t)
$$
$$
= \frac{5.795 - 5}{5.23 - 5} \times 100
$$
$$
= \frac{0.795}{0.23} \times 100 = 345.65 \, ^\circ\mathrm{C}
$$

## 3.9 ELECTRICAL ENERGY, POWER

Consider a conductor with end points A and B, in which a current $I$ is flowing from A to B. The electric potential at A and B are denoted by $V(A)$ and $V(B)$ respectively. Since current is flowing from A to B, $V(A) > V(B)$ and the potential difference across AB is $V = V(A) - V(B) > 0$.

In a time interval $\Delta t$, an amount of charge $\Delta Q = I \Delta t$ travels from A to B. The potential energy of the charge at A, by definition, was $Q \, V(A)$ and similarly at B, it is $Q \, V(B)$. Thus, change in its potential energy $\Delta U_{\text{pot}}$ is
$$
\Delta U_{\text{pot}} = \text{Final potential energy} - \text{Initial potential energy}
$$
$$
= \Delta Q [V(B) - V(A)] = -\Delta Q \, V
$$
$$
= -I V \Delta t < 0 \tag{3.28}
$$

If charges moved without collisions through the conductor, their kinetic energy would also change so that the total energy is unchanged. Conservation of total energy would then imply that,
$$
\Delta K = -\Delta U_{\text{pot}} \tag{3.29}
$$
that is,
$$
\Delta K = I V \Delta t > 0 \tag{3.30}
$$

Thus, in case charges were moving freely through the conductor under the action of electric field, their kinetic energy would increase as they move. We have, however, seen earlier that on the average, charge carriers do not move with acceleration but with a steady drift velocity. This is because of the collisions with ions and atoms during transit. During collisions, the energy gained by the charges thus is shared with the atoms. The atoms vibrate more vigorously, i.e., the conductor heats up. Thus, in an actual conductor, an amount of energy dissipated as heat in the conductor during the time interval $\Delta t$ is,
$$
\Delta W = I V \Delta t \tag{3.31}
$$
The energy dissipated per unit time is the power dissipated $P = \Delta W / \Delta t$ and we have,
$$
P = I V \tag{3.32}
$$