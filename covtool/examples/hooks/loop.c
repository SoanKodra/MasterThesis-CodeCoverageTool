int work(int x)
{
    if (x > 2)
        return x * 2;
    return x;
}

int main(void)
{
    int count = work(1);
    while (1) {
        count += work(count);
        if (count > 100)
            count = 0;
    }
}

