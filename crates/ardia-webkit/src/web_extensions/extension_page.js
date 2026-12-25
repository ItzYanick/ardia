(() => {
  const permissions = globalThis.chrome?.permissions;
  if (!permissions) return;
  const contains = permissions.contains.bind(permissions);
  permissions.contains = (wanted, answer) => {
    try {
      return answer ? contains(wanted, answer) : contains(wanted);
    } catch {
      return answer ? void answer(false) : Promise.resolve(false);
    }
  };
  Object.defineProperty(globalThis, Symbol("ardia.permissions"), { value: permissions });
})();
