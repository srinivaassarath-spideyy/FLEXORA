import { motion } from "framer-motion";
import { Zap, Cpu, Fan, Droplets, Lightbulb } from "lucide-react";

function DigitalTwin({ fanState, pumpState, ledState, gridStatus }) {
  const loads = [
    {
      name: "FAN",
      state: fanState,
      icon: Fan,
    },
    {
      name: "PUMP (SIM)",
      state: pumpState,
      icon: Droplets,
    },
    {
      name: "LED (SIM)",
      state: ledState,
      icon: Lightbulb,
    },
  ];

  const isActive = (state) => state === "ACTIVE";

  return (
    <section className="digital-twin-section">
      <div className="twin-heading">
        <div>
          <p>DIGITAL TWIN • ILLUSTRATIVE FLOW</p>
          <h3>Device & simulated load topology</h3>
        </div>

        <span className={`twin-grid-status ${gridStatus.toLowerCase()}`}>
          GRID: {gridStatus}
        </span>
      </div>

      <div className="digital-twin">

        {/* GRID SOURCE */}
        <div className="twin-grid-source">
          <div className="twin-node grid-node">
            <Zap size={30} />
          </div>
          <span>GRID</span>
        </div>

        {/* FLOW GRID → AI */}
        <div className="flow-vertical">
          <div className="flow-line"></div>
          <motion.div
            className="energy-particle vertical-particle"
            animate={{ top: ["0%", "85%"] }}
            transition={{
              duration: 1.4,
              repeat: Infinity,
              ease: "linear",
            }}
          />
        </div>

        {/* RULE ENGINE */}
        <motion.div
          className="ai-core"
          animate={{
            scale: [1, 1.03, 1],
          }}
          transition={{
            duration: 2,
            repeat: Infinity,
          }}
        >
          <div className="ai-core-ring"></div>

          <div className="ai-core-inner">
            <Cpu size={34} />
            <span>FLEXORA</span>
            <small>RULE ENGINE</small>
          </div>
        </motion.div>

        {/* BRANCH LINE */}
        <div className="twin-branches">
          {loads.map((load) => (
            <div className="twin-branch" key={load.name}>
              <div className="branch-line"></div>

              {isActive(load.state) && (
                <motion.div
                  className="energy-particle branch-particle"
                  animate={{ left: ["0%", "90%"] }}
                  transition={{
                    duration: 1.2,
                    repeat: Infinity,
                    ease: "linear",
                  }}
                />
              )}
            </div>
          ))}
        </div>

        {/* LOAD NODES */}
        <div className="twin-loads">
          {loads.map((load) => {
            const Icon = load.icon;
            const active = isActive(load.state);

            return (
              <motion.div
                className={`twin-load ${load.state.toLowerCase()}`}
                key={load.name}
                animate={{
                  scale: active ? [1, 1.04, 1] : 1,
                }}
                transition={{
                  duration: 1.5,
                  repeat: active ? Infinity : 0,
                }}
              >
                <div className="twin-load-icon">
                  <Icon size={26} />
                </div>

                <strong>{load.name}</strong>

                <span>{load.state}</span>
              </motion.div>
            );
          })}
        </div>

      </div>
    </section>
  );
}

export default DigitalTwin;