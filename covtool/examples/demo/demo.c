int clamp(int x, int lo, int hi)
{
    if (x < lo)
        return lo;
    if (x > hi) {
        return hi;
    }
    return x;
}

int sum(int n)
{
    int total = 0;
    for (int i = 0; i < n; i++) {
        total += i;
    }
    while (total > 100)
        total -= 10;
    return total;
}
