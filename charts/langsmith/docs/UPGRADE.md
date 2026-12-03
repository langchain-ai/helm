# General Upgrade Instructions

## Before upgrading to 0.19

Chart 0.19 uses SmithDB for all trace ingestion and queries. It removes both bundled and external ClickHouse support and the ClickHouse-to-SmithDB migration Job. **Do not upgrade a release that still depends on ClickHouse or has an incomplete migration.** Upgrading removes the chart-managed ClickHouse workloads; it does not copy data to SmithDB.

1. Back up ClickHouse and your Helm values. While still on chart 0.18.x, follow the [SmithDB migration guide](https://docs.langchain.com/langsmith/self-host-smithdb-install). Let the history migration finish, switch ingestion and queries to SmithDB, and verify that you can read both historical and newly ingested traces.
2. Migrate legacy API callers and confirm LangSmith no longer writes traces to ClickHouse. Follow [Checking whether LangSmith still reads ClickHouse](GET-CLICKHOUSE-READS.md) to verify seven days with no ClickHouse reads on 0.18.x before upgrading. Keep your ClickHouse backup until you have validated 0.19. If you cannot complete the migration or verify the cutover, stay on 0.18.x and contact [LangChain support](https://support.langchain.com).
3. Prepare a clean values file. SmithDB ingestion, SmithDB queries, and the Go ingestion queue always run in 0.19, so `smithdb.enabled`, `smithdb.langsmith.ingestion.enabled`, `smithdb.langsmith.query.enabled`, and `ingestQueue.enabled` were removed. Delete them; a leftover `true` is ignored, and `false` fails the render. Preserve the SmithDB metastore connection and object store settings used for the migration so the upgraded release uses the same data. Remove `clickhouse`, `images.clickhouseImage`, `backend.clickhouseMigrations`, `config.blobStorage.chSearchEnabled`, `smithdb.migration`, and `smithdb.langsmith.migration`, along with any custom ClickHouse environment variables (including temporary cutover overrides such as `CLICKHOUSE_QUERY_ENABLED`). The separate SmithDB metastore schema migration is still part of the chart. Do not use `--reuse-values`, which can carry the removed settings forward.
4. After upgrading, confirm the SmithDB workloads are Ready, then ingest a new trace and verify that you can read it and a historical trace.

## Upgrade the chart

If you don't have the repo added, run the following command to add it:
```bash
helm repo add langchain https://langchain-ai.github.io/helm/
```

Update your local helm repo
```bash
helm repo update
```

Run the following command to upgrade the chart(replace version with the version you want to upgrade to):
```bash
helm upgrade <release-name> langchain/langsmith --version <version> --values <path-to-values-file>
```

Verify that the upgrade was successful:
```bash
helm status <release-name>
```
Verify that the application and SmithDB pods are Ready and that migration Jobs have completed. Successful Jobs may be removed by their configured cleanup policy.

```bash
kubectl get pods,jobs
```

### Validate your deployment:

1. Run `kubectl get services`

    Output should look something like:

    ```bash
    NAME                    TYPE           CLUSTER-IP       EXTERNAL-IP                                                               PORT(S)        AGE
    langsmith-backend       ClusterIP      172.20.140.77    <none>                                                                    1984/TCP       35h
    langsmith-frontend      LoadBalancer   172.20.253.251   <external ip>   80:31591/TCP   35h
    langsmith-hub-backend   ClusterIP      172.20.112.234   <none>                                                                    1985/TCP       35h
    langsmith-playground    ClusterIP      172.20.153.194   <none>                                                                    3001/TCP       9h
    langsmith-postgres      ClusterIP      172.20.244.82    <none>                                                                    5432/TCP       35h
    langsmith-redis         ClusterIP      172.20.81.217    <none>                                                                    6379/TCP       35h
    ```

2. Curl the external ip of the `langsmith-frontend` service:

    ```bash
    curl <external ip>/api/tenants
    [{"id":"00000000-0000-0000-0000-000000000000","has_waitlist_access":true,"created_at":"2023-09-13T18:25:10.488407","display_name":"Personal","config":{"is_personal":true,"max_identities":1},"tenant_handle":"default"}]%
    ```

3. Visit the external ip for the `langsmith-frontend` service on your browser

    The Langsmith UI should be visible/operational

    ![.langsmith_ui.png](../langsmith_ui.png)
