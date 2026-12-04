export default function PageLink({ to, navigate, children, ...props }) {
  function follow(event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(to);
  }

  return <a href={to} onClick={follow} {...props}>{children}</a>;
}
