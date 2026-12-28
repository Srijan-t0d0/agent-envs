// Docker's seccomp profile blocks user namespaces, so Firefox runs with part of its
// own sandbox off. The container and firewall are the boundary; hide the warning bar.
pref("security.sandbox.warn_unprivileged_namespaces", false);
