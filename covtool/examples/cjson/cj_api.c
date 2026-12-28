/* Eigener Treiber fuer cJSON: benutzt die oeffentliche Schnittstelle
   breit und prueft sich selbst. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cJSON.h"
#include "coverage.h"

static int checks = 0;
static int fails = 0;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL line %d\n", __LINE__); } } while (0)

static void t_parse_print(void)
{
    const char *text = "{\"name\":\"Jack\",\"n\":[1,2.5,-3e2,true,false,null],"
                       "\"o\":{\"a\":\"x\\ty\\u00e4\\n\"},\"e\":[],\"f\":{}}";
    cJSON *root = cJSON_Parse(text);
    cJSON *n;
    char *s1;
    char *s2;
    CHECK(root != NULL);
    if (root == NULL) return;
    CHECK(cJSON_IsObject(root));
    n = cJSON_GetObjectItemCaseSensitive(root, "n");
    CHECK(cJSON_IsArray(n));
    CHECK(cJSON_GetArraySize(n) == 6);
    CHECK(cJSON_IsNumber(cJSON_GetArrayItem(n, 1)));
    CHECK(cJSON_IsTrue(cJSON_GetArrayItem(n, 3)));
    CHECK(cJSON_IsFalse(cJSON_GetArrayItem(n, 4)));
    CHECK(cJSON_IsNull(cJSON_GetArrayItem(n, 5)));
    CHECK(cJSON_IsBool(cJSON_GetArrayItem(n, 3)));
    CHECK(cJSON_IsString(cJSON_GetObjectItem(root, "NAME")));
    CHECK(cJSON_HasObjectItem(root, "o"));
    s1 = cJSON_Print(root);
    s2 = cJSON_PrintUnformatted(root);
    CHECK(s1 != NULL && s2 != NULL);
    if (s2 != NULL) {
        cJSON *again = cJSON_Parse(s2);
        CHECK(again != NULL);
        CHECK(cJSON_Compare(root, again, 1));
        cJSON_Delete(again);
    }
    cJSON_free(s1);
    cJSON_free(s2);
    cJSON_Delete(root);
}

static void t_numbers_strings(void)
{
    cJSON *a = cJSON_Parse("[0,-0,1e5,1E-5,123456789012,0.1,3.14159,\"\\ud83d\\ude00\",\"\\u20ac\",\"\\\"q\\\\\\/\"]");
    cJSON *s;
    char *out;
    CHECK(a != NULL);
    if (a != NULL) {
        out = cJSON_PrintUnformatted(a);
        CHECK(out != NULL);
        cJSON_free(out);
        cJSON_Delete(a);
    }
    s = cJSON_CreateString("a\"b\\c\n\t\r\b\f\x01z");
    CHECK(s != NULL);
    out = cJSON_PrintUnformatted(s);
    CHECK(out != NULL);
    cJSON_free(out);
    cJSON_Delete(s);
}

static void t_errors(void)
{
    const char *bad[] = { "", "{", "[1,", "{\"a\" 1}", "[1 2]", "\"abc", "tru",
                          "{\"a\":}", "[\"\\x\"]", "-", "nul", "[1] x" };
    const char *end = NULL;
    unsigned i;
    cJSON *j;
    for (i = 0; i < sizeof(bad) / sizeof(bad[0]); i++) {
        j = cJSON_ParseWithOpts(bad[i], &end, 1);
        CHECK(j == NULL);
        cJSON_Delete(j);
        (void)cJSON_GetErrorPtr();
    }
    j = cJSON_ParseWithOpts("[1] x", &end, 0);
    CHECK(j != NULL);
    cJSON_Delete(j);
    CHECK(cJSON_Parse(NULL) == NULL);
    CHECK(cJSON_GetArraySize(NULL) == 0);
    CHECK(cJSON_GetObjectItem(NULL, "a") == NULL);
    CHECK(!cJSON_AddItemToArray(NULL, NULL));
    CHECK(!cJSON_Compare(NULL, NULL, 0));
}

static void t_build(void)
{
    cJSON *o = cJSON_CreateObject();
    cJSON *arr;
    int ints[3] = { 1, 2, 3 };
    const char *strs[2] = { "a", "b" };
    double dbl[2] = { 1.5, 2.5 };
    char *s;
    CHECK(o != NULL);
    CHECK(cJSON_AddNullToObject(o, "nul") != NULL);
    CHECK(cJSON_AddTrueToObject(o, "t") != NULL);
    CHECK(cJSON_AddFalseToObject(o, "f") != NULL);
    CHECK(cJSON_AddBoolToObject(o, "b", 1) != NULL);
    CHECK(cJSON_AddNumberToObject(o, "num", 42.0) != NULL);
    CHECK(cJSON_AddStringToObject(o, "str", "hello") != NULL);
    CHECK(cJSON_AddRawToObject(o, "raw", "{\"x\":1}") != NULL);
    CHECK(cJSON_AddObjectToObject(o, "sub") != NULL);
    arr = cJSON_AddArrayToObject(o, "arr");
    CHECK(arr != NULL);
    cJSON_AddItemToArray(arr, cJSON_CreateNumber(7));
    cJSON_AddItemToArray(arr, cJSON_CreateString("seven"));
    cJSON_AddItemToArray(arr, cJSON_CreateStringReference("ref"));
    cJSON_AddItemToObject(o, "ints", cJSON_CreateIntArray(ints, 3));
    cJSON_AddItemToObject(o, "dbls", cJSON_CreateDoubleArray(dbl, 2));
    cJSON_AddItemToObject(o, "strs", cJSON_CreateStringArray(strs, 2));
    cJSON_AddItemToObjectCS(o, "cs", cJSON_CreateBool(0));
    s = cJSON_PrintUnformatted(o);
    CHECK(s != NULL);
    cJSON_free(s);
    s = cJSON_PrintBuffered(o, 64, 1);
    CHECK(s != NULL);
    cJSON_free(s);
    cJSON_Delete(o);
}

static void t_modify(void)
{
    cJSON *a = cJSON_Parse("[0,1,2,3,4,5]");
    cJSON *o = cJSON_Parse("{\"a\":1,\"b\":2,\"c\":3}");
    cJSON *d;
    CHECK(a != NULL && o != NULL);
    if (a == NULL || o == NULL) {
        cJSON_Delete(a);
        cJSON_Delete(o);
        return;
    }
    cJSON_InsertItemInArray(a, 2, cJSON_CreateNumber(99));
    cJSON_ReplaceItemInArray(a, 0, cJSON_CreateString("first"));
    d = cJSON_DetachItemFromArray(a, 1);
    CHECK(d != NULL);
    cJSON_Delete(d);
    cJSON_DeleteItemFromArray(a, 0);
    CHECK(cJSON_GetArraySize(a) == 5);
    cJSON_ReplaceItemInObject(o, "b", cJSON_CreateString("two"));
    cJSON_ReplaceItemInObjectCaseSensitive(o, "c", cJSON_CreateTrue());
    d = cJSON_DetachItemFromObject(o, "a");
    CHECK(d != NULL);
    cJSON_Delete(d);
    cJSON_DeleteItemFromObject(o, "b");
    CHECK(cJSON_GetObjectItem(o, "b") == NULL);
    d = cJSON_Duplicate(o, 1);
    CHECK(d != NULL && cJSON_Compare(o, d, 0));
    cJSON_Delete(d);
    d = cJSON_Duplicate(a, 0);
    CHECK(d != NULL);
    cJSON_Delete(d);
    cJSON_Delete(a);
    cJSON_Delete(o);
}

static void t_misc(void)
{
    char buf[256];
    char mini[] = "{ \"a\" : [ 1 , 2 ] , // comment\n \"b\" : /* c */ \"x y\" }";
    cJSON *n = cJSON_CreateNumber(1.0);
    cJSON *s = cJSON_CreateString("abc");
    cJSON *t;
    cJSON_Hooks h;
    CHECK(cJSON_Version() != NULL);
    cJSON_Minify(mini);
    CHECK(strchr(mini, ' ') != NULL);
    t = cJSON_Parse(mini);
    CHECK(t != NULL);
    CHECK(cJSON_PrintPreallocated(t, buf, (int)sizeof(buf), 0));
    CHECK(!cJSON_PrintPreallocated(t, buf, 4, 0));
    cJSON_Delete(t);
    cJSON_SetNumberValue(n, 5.5);
    CHECK(cJSON_GetNumberValue(n) > 5.0);
    CHECK(cJSON_SetValuestring(s, "a longer string value") != NULL);
    CHECK(cJSON_GetStringValue(s) != NULL);
    CHECK(cJSON_GetStringValue(n) == NULL);
    CHECK(!cJSON_IsInvalid(n));
    CHECK(!cJSON_IsRaw(n));
    t = cJSON_CreateArray();
    cJSON_AddItemReferenceToArray(t, s);
    cJSON_Delete(t);
    cJSON_Delete(s);
    cJSON_Delete(n);
    h.malloc_fn = malloc;
    h.free_fn = free;
    cJSON_InitHooks(&h);
    cJSON_InitHooks(NULL);
}

#ifdef __AVR__
static int uart_put(char c, FILE *f)
{
    (void)f;
    cov_platform_putc(c);
    return 0;
}
static FILE uartout = FDEV_SETUP_STREAM(uart_put, NULL, _FDEV_SETUP_WRITE);
#else
int _write(int fd, char *buf, int len)
{
    int i;
    (void)fd;
    for (i = 0; i < len; i++) {
        cov_platform_putc(buf[i]);
    }
    return len;
}
#endif

int main(void)
{
    cov_platform_init();
    cov_init();
#ifdef __AVR__
    stdout = &uartout;
#else
    setvbuf(stdout, NULL, _IONBF, 0);
#endif
    t_parse_print();
    t_numbers_strings();
    t_errors();
    t_build();
    t_modify();
    t_misc();
    printf("cj_api: checks=%d fails=%d\n", checks, fails);
    fflush(stdout);
    for (;;) {
        cov_poll();
    }
}
