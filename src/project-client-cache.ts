export type ProjectClientFactory<TClient> = (projectRoot: string) => TClient;

export class ProjectClientCache<TClient> {
  private readonly clientsByProjectRoot = new Map<string, TClient>();
  private readonly factory: ProjectClientFactory<TClient>;

  constructor(factory: ProjectClientFactory<TClient>) {
    this.factory = factory;
  }

  resolve(projectRoot: string): TClient {
    const existing = this.clientsByProjectRoot.get(projectRoot);
    if (existing !== undefined) {
      return existing;
    }
    const created = this.factory(projectRoot);
    this.clientsByProjectRoot.set(projectRoot, created);
    return created;
  }

  clear(): void {
    this.clientsByProjectRoot.clear();
  }
}
