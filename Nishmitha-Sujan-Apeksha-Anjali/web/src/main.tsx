import "@fontsource-variable/host-grotesk/wght.css";
import "@fontsource-variable/newsreader/standard.css";
import "@fontsource-variable/newsreader/standard-italic.css";
import "./styles.css";
import { createRoot } from "react-dom/client";
import { Login } from "./Login";

import "./interactions.css";

createRoot(document.getElementById("root")!).render(<Login />);
